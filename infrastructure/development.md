# C1 development

Activate the existing private Cloud toolchain with `source /workspace/s0/env`. For this instance only, source `/workspace/mission/dev.env` privately to use PostgreSQL on 127.0.0.1:55432. The file contains credentials and is excluded from archives. Allocate a separate disposable PostgreSQL 16 database for integration tests. Test fixtures create synthetic accounts and trades.

From the repository root:

```bash
(cd backend && uv sync --frozen)
(cd frontend && npm ci)
alembic -c alembic.ini upgrade head
(cd backend && python -m adapters.farmer_data)
```

The seed imports bundled dated market observations. Structured locality declarations are supported when no directory entry is available. The optional PIN directory importer requires source version and matching checksum. Run `python -m adapters.identity_cli --help` from backend for details.

For the local demo, build the frontend with `(cd frontend && npm run build)` and run the API below. Open `http://127.0.0.1:8010` to use the built frontend and API at one origin. For live development only, start Vite in a separate terminal with the second command.

```bash
cd backend
APP_ENV=local COOKIE_SECURE=0 python -m bootstrap.serve --host 127.0.0.1 --port 8010
```

```bash
cd frontend
npm run dev -- --host 127.0.0.1
```

Use the same origin for cookies, browser requests and the Vite proxy. Native loopback HTTP may set APP_ENV=local and COOKIE_SECURE=0 in the server shell. The exception checks the request scheme, Host and immediate peer. Bind the service to 127.0.0.1 and disable proxy headers. The server defaults to secure cookies. An HTTPS preview requires an explicit PUBLIC_BASE_URL and the matching Vite host configuration. Use owner-only Cloud previews. The liveness route is /api/v1/health/live. After signing in, /api/v1/health/ready checks the database. Shut down the frontend and API with Ctrl-C in their terminals. Stop the development database container through the setup that started it.

Run the dedicated C1 checks against the disposable test database, with market seed loaded:

```bash
(cd backend && PYTHONPATH=. pytest ../tests/integration -q)
(cd frontend && npm run build)
(cd frontend && BASE_URL=http://127.0.0.1:8010 npm exec playwright test -- --config playwright.c1.config.ts c1-flow.spec.ts)
```

The historical Round 2 tests and their known results remain in the baseline ledger. Use the legacy dependency group only for their isolated workflow. C1 does not run local inference.

## Compose

Set MV_DB_PASSWORD_FILE to an absolute private file path following the [Compose runbook](../docs/implementation/RUNBOOK.md#private-compose-runtime). Start with `docker compose up --build -d`. PostgreSQL becomes healthy before the one-shot Alembic migration and seed. The application is published on the local machine on port 8010 and retains Secure cookies. Open the loopback URL in a compatible browser. Stop with `docker compose down` to preserve the isolated database volume.

## M01 schema and runtime notes

The 26 C05 product tables are present. `auth_attempts` is a supporting security table for shared authentication throttling. It stores hashed scope/subject buckets, attempt counts and window timestamps. Authentication counts attempts before verifying passwords so failed authentication still consumes the limit. Successful login clears the username failure counter and retains the IP limit. The adapter opportunistically purges obsolete buckets. Alembic's own version table is separate. Neither table adds a product module or queue. Revision 003 was the M01 baseline. Migration 006 protects evidence and 007 adds the owner and time index on durable action records.

The earlier container exited 255 because files transferred from the owner-only Cloud workspace retained their mode in the image. The non-root migration user could not read /srv/alembic.ini. The image now makes its application sources and config readable, and Compose passes Alembic the exact config path. Keep database secrets out of the build context.

## Optional Google voice in native development

For the native voice slice install the locked extra with `(cd backend && uv sync --frozen --extra voice)` and ensure ffmpeg and ffprobe are installed. Use approved Application Default Credentials. Enable only the speech services and locale/model/voice combinations that have been verified on the selected project. Set GOOGLE_CLOUD_PROJECT, STT_PROVIDER=google, STT_LOCATION, STT_MODEL and STT_LOCALES for recognition. For synthesis set TTS_PROVIDER=google and TTS_VOICE as a JSON map from the verified app locale tags to exact Google voice names. Unconfigured or unsupported locales use typed/manual controls. Never check in credential files. The base Compose image supports structured use without the optional voice dependencies.

The ordinary recorder limits capture to 30 seconds and the upload to 5 MiB. The server checks actual audio container and codec and derives a bounded mono WAV for recognition. The original bytes are separate, and ordinary audio is discarded. The confirmation validator has a separate 10-second and 1 MiB mode, and the human decision workflow is a later module. The M02 contract tests exercise local codec validation and synthetic Google responses. Actual Google entitlements, locale support and native-speaker results require separate evidence.

## Wishu history

Migration 004 adds private dialogue to the existing turns table. It keeps the provider transcript separate from corrections, and legacy rows receive no reconstructed text. The history endpoint is owner-scoped and paginated. Clearing an entry discards its optional text and replay response while preserving the request identity and commercial records. Voice confirmation evidence has its own later migration and retention policy.

HISTORY_RETENTION_DAYS controls how long new optional dialogue remains visible, from 1 to 90 days with a local default of 30. Expired entries are hidden immediately and retained content is cleared upon subsequent owner turn activity. That cleanup does not claim to purge backups or inactive accounts on a timer. Verify the retention and deletion policy before real use. Ordinary audio, model reasoning and prompts are excluded. Gemini can receive the current message, confirmed communication style and at most four same-task status summaries. Earlier dialogue, amounts and unknown preferences are excluded from that context.

For optional Gemini interpretation, set LLM_PROVIDER=google, LLM_MODEL and GOOGLE_MODEL_LOCATION for a verified model and project. The adapter requests JSON conforming to the typed interpretation and leaves thinking configuration unset. The application validates tool scope, target and numerical quotes. Real provider and locale compatibility remain pending until actually tested.
