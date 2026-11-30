"""Market price service: provider chain, cache, snapshot, normalization, recommendation (R-DATA-01..07)."""
from __future__ import annotations

import gzip
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .. import clock
from .. import db as dbm
from ..config import settings
from ..domain import market as dm
from ..domain.resolve import metro_districts
from ..domain.units import DomainError, hash_obj
from ..providers.market import ATTRIBUTION, LICENCE, SOURCE_NAME, DharunProvider, ProviderError

CACHE_MINUTES = 30


class MarketService:
    def __init__(self, provider: DharunProvider | None = None):
        self.provider = provider or DharunProvider()

    # ---------- snapshot ----------
    def import_snapshot(self, c: sqlite3.Connection, directory: Path | None = None) -> int:
        d = directory or settings.snapshot_dir
        man = d / "manifest.json"
        if not man.exists():
            return 0
        m = json.loads(man.read_text(encoding="utf-8"))
        f = d / m["file"]
        if not f.exists():
            return 0
        import hashlib
        if hashlib.sha256(f.read_bytes()).hexdigest() != m.get("sha256"):
            raise DomainError("INTERNAL", "snapshot hash mismatch")
        n = 0
        with dbm.tx(c):
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                for line in fh:
                    rec = dm.normalize_record(json.loads(line), origin="snapshot", source_version=m.get("source_version"),
                                              retrieved_at=m.get("retrieved_at", ""))
                    if rec:
                        n += self._upsert(c, rec, None)
            self._learn_names(c)
        return n

    def _upsert(self, c: sqlite3.Connection, r: dict[str, Any], fetch_id: str | None) -> int:
        cur = c.execute(
            "INSERT OR REPLACE INTO market_observations(fetch_id, origin, commodity, variety, grade, state, district, market, obs_date,"
            " min_paise_per_quintal, max_paise_per_quintal, modal_paise_per_quintal, source_version, retrieved_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (fetch_id, r["origin"], r["commodity"], r["variety"], r["grade"], r["state"], r["district"], r["market"], r["obs_date"],
             r["min_paise_per_quintal"], r["max_paise_per_quintal"], r["modal_paise_per_quintal"], r["source_version"], r["retrieved_at"]))
        return cur.rowcount

    def _learn_names(self, c: sqlite3.Connection) -> None:
        c.execute("INSERT OR IGNORE INTO commodity_names(name) SELECT DISTINCT commodity FROM market_observations")
        c.execute("INSERT OR IGNORE INTO district_names(state, district) SELECT DISTINCT state, district FROM market_observations WHERE district <> ''")

    # ---------- live fetch with 30 minute cache ----------
    def _live(self, c: sqlite3.Connection, commodity: str, state: str | None, tried: list[dict[str, Any]]) -> bool:
        key = hash_obj({"c": commodity, "s": state})
        cutoff = clock.iso(clock.now() - timedelta(minutes=CACHE_MINUTES))
        hit = c.execute("SELECT 1 FROM market_fetches WHERE query_json=? AND status='ok' AND retrieved_at>=? LIMIT 1", (key, cutoff)).fetchone()
        if hit:
            tried.append({"provider": "dharun", "result": "cache_fresh"})
            return True
        fid, now = dbm.new_id(), clock.iso()
        try:
            res = self.provider.fetch(commodity=commodity, state=state)
        except ProviderError as e:
            with dbm.tx(c):
                c.execute("INSERT INTO market_fetches(id, provider, query_json, http_status, status, retrieved_at, record_count) VALUES(?,?,?,?,?,?,0)",
                          (fid, "dharun", key, None, f"failed:{e}", now))
            tried.append({"provider": "dharun", "result": f"failed:{e}"})
            return False
        recs = [r for r in (dm.normalize_record(x, origin="live", source_version=res["source_version"], retrieved_at=now) for x in res["rows"]) if r]
        with dbm.tx(c):
            c.execute("INSERT INTO market_fetches(id, provider, query_json, http_status, status, retrieved_at, record_count) VALUES(?,?,?,?,?,?,?)",
                      (fid, "dharun", key, res["http_status"], "ok", now, len(recs)))
            for r in recs:
                self._upsert(c, r, fid)
            self._learn_names(c)
        tried.append({"provider": "dharun", "result": f"ok:{len(recs)} rows"})
        return True

    def _rows(self, c: sqlite3.Connection, commodity: str, state: str | None, since: date) -> list[dict[str, Any]]:
        q = "SELECT * FROM market_observations WHERE commodity=? AND obs_date>=?"
        args: list[Any] = [commodity, since.isoformat()]
        if state:
            q += " AND state=?"
            args.append(state)
        rows = [dict(r) for r in c.execute(q + " ORDER BY obs_date DESC", args)]
        best: dict[tuple[str, str, str], dict[str, Any]] = {}
        for r in rows:  # newest date first; prefer live over snapshot on the same date
            k = (r["market"], r["variety"], r["grade"])
            cur = best.get(k)
            if cur is None or (r["obs_date"] == cur["obs_date"] and r["origin"] == "live" and cur["origin"] != "live"):
                best[k] = r
        return list(best.values())

    # ---------- public ----------
    def get_prices(self, c: sqlite3.Connection, *, commodity: str, state: str | None = None, district: str | None = None,
                   market: str | None = None, variety: str | None = None) -> dict[str, Any]:
        today = clock.today_ist()
        tried: list[dict[str, Any]] = []
        live_ok = self._live(c, commodity, state, tried)
        rows = self._rows(c, commodity, state, today - timedelta(days=30))
        if not rows and state:  # nothing for that state: widen and say so (R-DATA-05.2)
            rows = self._rows(c, commodity, None, today - timedelta(days=30))
            widened = bool(rows)
        else:
            widened = False
        if not rows:
            tried.append({"provider": "cache", "result": "0 rows"})
            tried.append({"provider": "snapshot", "result": "0 rows"})
            raise DomainError("DATA_UNAVAILABLE", "no price records found", providers_tried=tried)
        origins = {r["origin"] for r in rows}
        if "live" not in origins:
            tried.append({"provider": "snapshot", "result": f"{len(rows)} rows"})
        elif not live_ok:
            tried.append({"provider": "cache", "result": f"{len(rows)} rows"})
        latest = max(r["obs_date"] for r in rows)
        latest_rows = [r for r in rows if r["obs_date"] == latest]
        eff_state = state if (state and not widened) else None
        stats = dm.recommend(rows, today=today, state=eff_state, district=district, metro_districts=metro_districts(eff_state, district), variety=variety)
        narrow = latest_rows
        geo_note, scope = "all India", "all_india"
        if eff_state:
            narrow, geo_note, scope = [r for r in latest_rows if r["state"] == eff_state], f"state {eff_state}", "state"
            if district:
                dd = [r for r in narrow if r["district"].casefold() == district.casefold()]
                if dd:
                    narrow, geo_note, scope = dd, f"district {district}", "district"
        if market:
            mm = [r for r in narrow if market.casefold() in r["market"].casefold()]
            narrow = mm or narrow
        n_total = len(narrow)
        pub = [dm.public_record(r, today) for r in sorted(narrow, key=lambda x: x["market"])[:30]]
        fresh = dm.freshness(date.fromisoformat(latest), today)
        live = next((r for r in rows if r["origin"] == "live"), None)
        prov = {
            "provider": "dharun" if "live" in origins else "snapshot", "source": SOURCE_NAME, "licence": LICENCE,
            "attribution": ATTRIBUTION, "retrieved_at": (live or rows[0])["retrieved_at"],
            "source_version": (live or rows[0])["source_version"], "origin": "live" if "live" in origins else "snapshot",
        }
        return {"commodity": commodity, "records": pub, "stats": stats, "freshness": fresh, "latest_obs_date": latest,
                "geography": {"state": state, "district": district, "shown": geo_note, "widened": widened, "scope": scope,
                      "requested_scope": "district" if district else ("state" if state else "all_india"), "n_total": n_total},
                "provenance": prov, "providers_tried": tried,
                "disclaimer": "Reported market reference prices, not buyer offers or guarantees."}
