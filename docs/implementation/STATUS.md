# V1 candidate · recovered implementation baseline

This checkpoint preserves the earlier incomplete implementation on top of the Round 2 history and the repository hygiene merge. It has no V1 acceptance status yet.

- Freeze: V1.0 Final Freeze R2, archive SHA-256 cd6a22ff5406a505cd6cd1b90ceae18fa3830a44c48339ff329d9d78b3bcf4ab.
- Round 2: 671cd4a123ef3f00619b7c7c76f0f1a387a3fd93.
- Main at reconciliation: 64d387ed8b92116ce3fd2c3b07bd819183c66bf4.
- Verification handover: cf9f998c4d450b26198a4aadbca1b8515febbee3 on test/v1-final-alignment. 70 obligations mapped. Standalone framework evidence and candidate acceptance are separate.
- Current slice: M01 local boot and identity. Existing development data stays in place. Verify revisions 001–003 and clean boot on a disposable PG16 database. The previous container reported Alembic could not load script_location; its configuration file was root-owned 0600 and unreadable by the runtime user.
- Acceptance remains pending for clean boot and dedicated origin, cookie, account switching and role checks. Google voice, persistent history and voice decision evidence remain future checkpoints.
- Keep the existing private recovery archive outside the repository. The OpenAPI declaration generator is optional; its output is excluded. The procurement form request types are checked in as source.

## M01 · local boot and identity slice

- Recovered integration baseline: ef47be06c6921b5e37bc8f4c22a68c959c2b409f. M01 branch: feature/v1-m01-identity. The enclosing commit records the tested changes.
- Migration exit 255 reproduced from the original container logs and unreadable owner-only alembic.ini. Corrected Docker permissions, the Alembic path, and native startup. Disposable PostgreSQL 16 clean init and 001 → 003 → 001 → 003 retained the identity fixture. A fresh Compose app and migration completed, revision 003 with 5,700 cached observations, health and UI HTTP checks passed.
- `PYTHONPATH=. pytest -q ../tests/unit/test_identity_contracts.py ../tests/integration/test_identity_http.py ../tests/integration/test_farmer.py ../tests/integration/test_buyer_http.py ../tests/integration/test_supply_agreement_http.py` from backend: 26 passed. Disposable DB only. Scoped Ruff and mypy passed. `npm run build` passed.
- `BASE_URL=http://127.0.0.1:8010 npm exec playwright test -- --config playwright.c1.config.ts c1-flow.spec.ts` from frontend: two passed. The same two passed on the disposable Compose endpoint. Publication assertion uses a dedicated status locator and still requires PUBLISHED and the stock row after reload. Two browser contexts verified role routes, account switching and logout without shared state.
- Focused live AntiGravity AUTH-01/02/03 assertions passed, including invalid role, stale auth, missing CSRF, account boundary, and loopback origin. Invalid LAN bind exits 2 through the supported startup command. The whole standalone toolkit was reviewed separately at its reported verification revision. Full AUTH-04/05/06, H02 historical privacy, broader schema obligations and signature gate remain pending until the dependent modules.
- Elephant review: retained all product tables and the technical auth_attempts limiter. Current app source, migrations and user data boundaries remain separate. No database changes to the previous instance. Goldfish review: split transient/loading status from the durable action outcome in the test, require actual loopback peer for non-Secure cookies, and reject unsafe binds before startup. Rechecked behavior via fresh same-origin local and container tests. These are sequential self-reviews.
- Next: M02 Google-only speech adapters, browser voice lifecycle, locale capability and real configured Google evidence. No provider calls during M01.
