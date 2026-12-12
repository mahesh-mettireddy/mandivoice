# Owner Post-Deployment Verification Checklist (`OBL_MANUAL_LIVE_DEPLOY`)

This procedure is executed ONLY by the integration/release owner after an authorized deployment to Cloud Run (`asia-south1`) and Cloud SQL PostgreSQL 16 (never executed automatically by the verification toolkit).

## Preconditions
- Deployment uses an immutable Artifact Registry digest, dedicated Cloud SQL PostgreSQL 16 instance, single controlled `alembic upgrade head` migration owner, non-root container, and Secret Manager / ADC credentials.
- `DEMO_ACCOUNTS_ENABLED=false` and a non-default strong admin password is injected via deployment configuration.

## Verification Steps (Record Command, Output Digest, Date, and Revision)
1. **Liveness & Readiness Separation (`GET /api/v1/health/live`, `GET /api/v1/health/ready`)**
   - Verify HTTP `200`, deployed Git revision / image digest matches the tested release commit, and zero secret/credential values appear in diagnostics.
2. **Core Auth & RBAC Smoke**
   - Register two isolated verification users (`SELLER`, `BUYER`) via `/api/v1/auth/register` + locality confirmation; confirm customer request to `/api/v1/admin/stats` returns HTTP `403` and public unauthenticated `/api/v1/me` returns HTTP `401`.
3. **Genuine Market & Provider Smoke (Authorized)**
   - Verify `/api/v1/market/references` returns genuine AGMARKNET/cache metadata with exact `observed_on`, `unit`, `geographic_scope`, and zero simulated prices.
   - Run one controlled text/voice turn confirming verified `gemini-3.5-flash-lite` + Google STT/TTS telemetry is sanitized (no raw transcript, private cap, or key).
4. **Evidence Consolidation**
   - Feed sanitized JUnit XML, oracle batch output, browser results, and deployment check JSON into `python -m verification.reporting.render` and archive under CI/release evidence without secrets.
