# C1 development

Activate the existing private Cloud toolchain with `source /workspace/s0/env`. For this instance only, source `/workspace/mission/dev.env` privately to use PostgreSQL on 127.0.0.1:55432. The file contains credentials and is excluded from archives. Allocate a separate disposable PostgreSQL 16 database for integration tests. Test fixtures create synthetic accounts and trades.

From the repository root:

```bash
(cd backend && uv sync --frozen)
(cd frontend && npm ci)
alembic upgrade head
(cd backend && python -m adapters.farmer_data)
```

The seed imports bundled dated market observations. Structured locality declarations are supported when no directory entry is available. The optional PIN directory importer requires source version and matching checksum. Run `python -m adapters.identity_cli --help` from backend for details.

In separate terminals, retaining their process handles:

```bash
cd backend
uvicorn bootstrap.app:app --host 127.0.0.1 --port 8010 --no-access-log
```

```bash
cd frontend
npm run dev -- --host 127.0.0.1
```

Use the same origin for cookies, browser requests and the Vite proxy. For local HTTP set COOKIE_SECURE=0 in the server shell. The server defaults to secure cookies. An HTTPS preview requires an explicit PUBLIC_BASE_URL and the matching Vite host configuration. Use owner-only Cloud previews. The liveness route is /api/v1/health/live. After signing in, /api/v1/health/ready checks the database. Shut down the frontend and API with Ctrl-C in their terminals. Stop the development database container through the setup that started it.

Run the dedicated C1 checks against the disposable test database, with market seed loaded:

```bash
(cd backend && PYTHONPATH=. pytest ../tests/integration -q)
(cd frontend && npm run build)
(cd frontend && npm exec playwright test -- --config playwright.c1.config.ts)
```

The historical Round 2 tests and their known results remain in the baseline ledger. Use the legacy dependency group only for their isolated workflow. C1 does not run local inference.

## Compose

Export POSTGRES_PASSWORD and COMPOSE_DATABASE_URL privately. The latter points to the db service on 5432 and uses the mandivoice database and role. Start with `docker compose up --build -d`. PostgreSQL becomes healthy before the one-shot Alembic migration and seed. The application binds to the local machine on port 8010. Stop with `docker compose down` to preserve the isolated database volume.
