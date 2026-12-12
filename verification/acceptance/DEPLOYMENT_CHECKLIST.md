# Owner Deployment Verification Checklist (`OBL_MANUAL_LIVE_DEPLOY`) — Final Freeze R2

This procedure supports the chosen deployment target executed by the integration/release owner after C1 implementation passes required gates (never executed automatically by the verification toolkit):
- **Primary Demo Target (`LOCAL_PG16_SAME_ORIGIN`):** Clean local laptop checkout running real PostgreSQL 16 + FastAPI serving built React/Vite static assets on one loopback origin, two independent browser profiles, and live Google AI/STT/TTS APIs when connectivity is available. Undeployed Cloud Run / Cloud SQL checks MUST remain explicitly `cloud_deployment_status = "NOT_RUN"`.
- **Optional Cloud Target (`CLOUD_RUN_CLOUD_SQL`):** Authorized Cloud Run (`asia-south1`) + Cloud SQL PostgreSQL 16 deployment using an immutable Artifact Registry digest, single controlled `alembic upgrade head` migration owner, non-root container, and Secret Manager / ADC credentials.

## Preconditions
- `DEMO_ACCOUNTS_ENABLED=false`, `LOCAL_LOOPBACK_HTTP=false` on any non-loopback/LAN/cloud host, and strong admin credentials injected via deployment config or Secret Manager.
- Local deployment never claims offline AI and keeps network-loss fallback distinct from PostgreSQL failure.

## Verification Steps (Record Command, Output Digest, Date, Target, and Revision)
1. **Selected Target Identity & Readiness (`GET /api/v1/health/live`, `GET /api/v1/health/ready`)**
   - Verify HTTP `200`, matching Git revision, and zero secret/credential leakage.
2. **Core Auth, Loopback Cookie & RBAC Smoke**
   - Register two isolated verification users (`SELLER`, `BUYER`) across two browser profiles; confirm `/api/v1/admin/stats` returns `403` to customers, unauthenticated `/api/v1/me` returns `401`, and `localhost` vs `127.0.0.1` / hostile `Origin` mismatches fail `400/403`.
3. **Genuine Market & Google Provider Smoke (Authorized)**
   - Verify `/api/v1/market/references` returns genuine AGMARKNET/cache metadata with exact `observed_on`, `unit`, `geographic_scope`, and zero simulated prices.
   - Verify core structured commerce continues when connectivity/AI is unavailable while PostgreSQL remains healthy.
4. **Evidence Consolidation**
   - Record `selected_target` (`LOCAL_PG16_SAME_ORIGIN` or `CLOUD_RUN_CLOUD_SQL`) and `cloud_deployment_status` (`NOT_RUN` unless cloud checks actually ran) in manual evidence passed to `verification/acceptance/runner.py`.
