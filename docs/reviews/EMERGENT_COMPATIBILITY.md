# Independent compatibility verification (Emergent)

Date: 2026-12-13 (UTC). Scope: import, verify, start, observe. No application code was changed.

## 1. Imported revision

- Source branch: `integration/v1-candidate`, cloned with full history.
- HEAD: `fe0f1cbd56ca4521cc1b2c8d40a5ec497a8c46b7`. This is the baseline itself. A re-fetch before documentation showed the remote tip still at `fe0f1cb`, 0 commits ahead.
- Review branch: `review/emergent-quality`, created from `fe0f1cb`. Only `README.md`, this file and `docs/img/v1/*.jpg` were added or changed.

## 2. Runtime compatibility

| Component | Required | Found or provisioned | Result |
|---|---|---|---|
| Python | 3.11 + uv | 3.11.18, uv present | Compatible. `uv sync --frozen --extra voice` succeeded, and the `google.auth` import check passed |
| Node / Vite / TypeScript | Node 22 + npm | Node 24.14, npm | Compatible with a deviation. `npm ci` and `npm run build` (tsc + Vite 8) passed on Node 24. Node 22 itself was not tested |
| PostgreSQL | 16 | 16.16 installed from apt.postgresql.org into a throwaway cluster on 127.0.0.1:55433 | Compatible |
| FFmpeg / ffprobe | required for voice | 5.1.9 (Debian) installed | Compatible |
| Docker / Compose | optional path | not available in this sandbox | Compose path NOT RUN |
| Google ADC, Gemini, STT/TTS, Agmarknet key | opt-in | none supplied | Not configured, by design |

## 3. Startup result

1. `alembic upgrade head` on an empty database reached revision `007`, with 28 public tables.
2. `python -m adapters.farmer_data` printed "Market observations inserted or updated 5700". The database then held 51 commodities, 538 markets, 20 states, all `observed_on = 2026-11-29` and all from source "Agmarknet (data.gov.in) via api.dharun.dev". The snapshot SHA-256 matches the manifest.
3. `python -m bootstrap.serve`: started. Port 8010 is taken by sandbox infrastructure, so side ports were used. This was an environment setting only.
4. Probes:
   - Liveness `GET /api/v1/health/live` returned 200.
   - Readiness returned 401 when signed out and 200 when signed in, as the runbook documents (R2 C11).
   - The SPA served 200.
   - A signed-in Buyer in Salem received a `HISTORICAL` Tomato reference: observed 2026-11-29, 12 reports, Agmarknet source.
   - An unknown commodity returned a structured `unknown_reference` error.
   - A POST with a foreign Origin was rejected with 403.
5. Tests on a dedicated disposable database: 200 passed and 3 failed in the combined `tests/unit tests/integration` run. All three failures in `test_wishu_history.py` were `429 RATE_LIMITED` on registration. Run alone on a fresh database, that file passed 36/36. This matches the runbook's warning about repeated registration on one loopback address. It is test isolation, not product behaviour.

## 4. Public preview (HTTPS)

The unmodified app was served on the Emergent preview URL with `PUBLIC_BASE_URL` set to the public HTTPS origin. Secure cookies were on, and `APP_ENV` and `COOKIE_SECURE` were unset.

The sandbox ingress forwards an internal Host (`*.preview.emergentcf.cloud`). The app correctly refused this with `403 INVALID_HOST`, because it ignores `X-Forwarded-*` by design. A local nginx front end, acting as the TLS terminator would, pins `Host` to the fixed public hostname. The app still enforces Origin, CSRF, CSP and Secure+HttpOnly cookies. Caveat: every client reaches the app from 127.0.0.1, so they all share one IP rate-limit bucket.

## 5. Observations (not fixed: functional code is owned by AntiGravity)

- **O1 (low):** the CSP `default-src 'self'` with no `font-src data:` blocks one Vite-inlined `data:` WOFF2 font. The console shows a CSP violation, and the page still renders with the other font files.
- **O2 (info):** a signed-out `GET /api/v1/me` returns 401 on every landing load. This is the expected session probe, but it shows as a console error.
- **O3 (info):** with no Google provider, Wishu shows "Voice is unavailable for this language. Type instead." This is an honest degraded state.
- **O4 (test harness):** the combined pytest run hits the registration rate limiter (see §3.5).

## 6. Existing blockers (from the defect register, unchanged by this review)

- A01: runtime packaging and secure provider configuration.
- A02: browser audio playback.
- A06: live market data.
- A13: recorded multilingual authorization.
- Also: A05, A08 and A09 are CONFIRMED, and 13 further clusters are PARTIAL.
- External gates NOT_RUN: live Google, native-speaker review, the chosen-target deployment and independent release reviews.
