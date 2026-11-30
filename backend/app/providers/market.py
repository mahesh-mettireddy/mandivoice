"""Keyless Agmarknet mirror provider (api.dharun.dev). Values are rupees per quintal as the market reported them."""
from __future__ import annotations

from typing import Any

import httpx

BASE = "https://api.dharun.dev/v1/mandi"
MAX_BYTES = 6_000_000
SOURCE_NAME = "Agmarknet (data.gov.in) via api.dharun.dev"
LICENCE = "Government Open Data License - India"
ATTRIBUTION = "Mandi prices from Agmarknet, published on data.gov.in under the Government Open Data License - India."


class ProviderError(Exception):
    pass


class DharunProvider:
    name = "dharun"

    def __init__(self, base: str = BASE, timeout: float = 12.0, client: httpx.Client | None = None):
        self.base, self.timeout, self._client = base, timeout, client

    def fetch(self, *, commodity: str, state: str | None = None, district: str | None = None, limit: int = 1000) -> dict[str, Any]:
        params: dict[str, Any] = {"commodity": commodity, "limit": limit}
        if state:
            params["state"] = state
        if district:
            params["district"] = district
        c = self._client or httpx.Client(timeout=self.timeout, headers={"User-Agent": "MandiVoice/0.1 (+https://github.com/mahesh-mettireddy/mandivoice)"})
        try:
            r = c.get(self.base, params=params)
        except httpx.HTTPError as e:
            raise ProviderError(f"network: {type(e).__name__}") from e
        finally:
            if self._client is None:
                c.close()
        if r.status_code == 429:
            raise ProviderError("rate_limited")
        if r.status_code != 200:
            raise ProviderError(f"http_{r.status_code}")
        if len(r.content) > MAX_BYTES:
            raise ProviderError("response_too_large")
        try:
            body = r.json()
            data = body["data"]
            meta = body.get("meta", {})
        except (ValueError, KeyError) as e:
            raise ProviderError("bad_schema") from e
        if not isinstance(data, list):
            raise ProviderError("bad_schema")
        src = meta.get("source", {}) if isinstance(meta, dict) else {}
        return {"rows": data, "http_status": r.status_code, "source_version": str(src.get("version") or ""),
                "retrieved": str(src.get("retrieved") or ""), "note": meta.get("note") if isinstance(meta, dict) else None}
