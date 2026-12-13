# Run the V1 candidate privately

Use PostgreSQL 16, Python 3.11 with uv, Node.js 22 with npm, and FFmpeg. Keep credentials in private environment settings. For tests, create a disposable database and set `DATABASE_URL` to its `postgresql+psycopg` connection string.

From the checkout root, install from the committed locks and build the UI.

```bash
uv sync --project backend --frozen --python 3.11 --group dev --extra voice
backend/.venv/bin/python -c 'from google.auth.transport.requests import Request'
ffmpeg -version
ffprobe -version
npm --prefix frontend ci
npm --prefix frontend run build
```

Start one same-origin local instance. Run migrations against the intended database, then import the bundled dated market snapshot.

```bash
export APP_ENV=local COOKIE_SECURE=0 PYTHONPATH=backend:.
backend/.venv/bin/alembic -c alembic.ini upgrade head
backend/.venv/bin/python -m adapters.farmer_data
backend/.venv/bin/python -m bootstrap.serve --host 127.0.0.1 --port 8010
```

Check `/api/v1/health/live` on `http://127.0.0.1:8010`, then open the application there. `/api/v1/health/ready` probes core database access independently of Google. Only liveness is public. Check readiness from a signed-in session under R2 C11. Set `DISPOSABLE_DATABASE=true` only for a dedicated local test instance after checking the database destination. Supply `APP_REVISION` from `git rev-parse HEAD` only on a clean tested checkout. Stop the foreground server with Ctrl+C. The Compose path runs the same migrations and snapshot seed. See `.env.example` for its private settings. Use `docker compose down` to stop that project's services and retain its database volume.

With Playwright Chromium and the host's browser libraries ready, run the current tests from the checkout root.

```bash
PYTHONPATH=backend:. backend/.venv/bin/pytest -q tests/unit tests/integration
cd frontend
BASE_URL=http://127.0.0.1:8010 npm exec playwright test -- --config playwright.c1.config.ts
```

Use separate disposable databases for the API and browser runs. Repeated registration on one loopback address can hit the installed rate limiter. Keep the rate limiter enabled. A fresh database applies the same migration and seed commands.

Google features require explicitly verified project, service, region, model, voice and locale settings. The structured UI and manual review operate without Google. Keep recorded review disabled until live provider and hardware checks pass and the evidence storage and retention policy is verified.

The implementation record identifies the tested paths and pending gates. A restored source archive recovers the Git history, migration files, locked dependencies and evidence. Read the archive's restore guide before starting a new instance. [Implementation record](STATUS.md)

## Private Compose runtime

Use a private operator-owned directory outside the checkout and Docker build context. Supply absolute paths to files with mode 0400 or 0600, owned as seen inside the container by UID 10001. On a rootless engine this is a mapped host UID. Stage copies in a private directory using an authorized operator, leaving original credentials untouched. Do not loosen file permissions or pass values on command lines. Keep the evidence key and backups under separate restricted custody. Verify private backup retention and access before using real evidence.

The base stack requires MV_DB_PASSWORD_FILE with the existing database role password on one line, without surrounding whitespace. The database entrypoint reads this file and the two application processes construct a SQLAlchemy URL internally. Changing the file does not rotate the password in an existing database. Native processes continue to use DATABASE_URL. Do not set both options.

Use only the overlays needed by the chosen runtime. The examples assume private file paths have already been exported. The evidence overlay is required for migration of existing recordings and for recorded decisions. Its file must be exactly 32 raw bytes. Never replace a key for existing recordings.

    export COMPOSE_FILE=docker-compose.yml:compose.evidence.yaml
    docker compose config --quiet
    docker compose up --build -d
    docker compose ps
    docker compose down

Append `:compose.google.yaml` for a trusted Google ADC file and `:compose.market.yaml` for a one-line market key. The corresponding path variables are MV_EVIDENCE_KEY_FILE, MV_GOOGLE_ADC_FILE and MV_MARKET_KEY_FILE. Only the app receives the provider files. Migrations receive the database and optional evidence key. Native market ingestion accepts AGMARKNET_API_KEY_FILE. Provider selection and verified locale flags remain separate and opt-in. Leave them disabled pending entitlement and locale checks. Use the authenticated readiness route for database readiness and the unauthenticated live route for process liveness. Never print the effective configuration or credentials.
