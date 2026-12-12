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
