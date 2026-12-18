# MandiVoice — Cloud Decommissioning Report

**Purpose:** Record the verified shutdown and removal of all MandiVoice-specific Google Cloud Platform (GCP) infrastructure following the conclusion of the Scaler × Wispr Flow hackathon.

---

## 1. Project Identity & Scope

| Field | Value |
|---|---|
| Repository | `https://github.com/mahesh-mettireddy/mandivoice` |
| Hackathon final Git tag | `v1.0.0-hackathon` (`61c2ec932c170098ad559da868b3550e24dc8093`, pushed to `origin`) |
| GCP project ID | `mandivoice` |
| GCP project number | `790504924495` |
| GCP project name | `MandiVoice` |
| Authenticated owner | `maheshmettireddy55@gmail.com` (`roles/owner`, sole human owner) |
| Dedicated project? | **Yes** — confirmed zero shared workloads, zero external IAM owners, zero user-managed service account keys |
| Shared billing account | `billingAccounts/012802-8E27E4-BF7867` (**NOT closed** — shared by other active projects such as `causecall`, `kalki-triad-engine`, `triagepilot-dev`) |
| Former Cloud Run URL | `https://mandivoice-app-u2ortcizsa-el.a.run.app` |
| Primary region | `asia-south1` |
| UTC shutdown timestamp | **`2026-12-18T19:55:27Z`** |

---

## 2. Before-and-After Resource Inventory

| Resource Type | Before Shutdown | After Shutdown |
|---|---|---|
| Cloud Run services | `mandivoice-app` (`asia-south1`, active revision `mandivoice-app-00025-2w7`) | **Deleted** (`Listed 0 items`) |
| Cloud Run jobs | `mandivoice-migrate-job` (`asia-south1`) | **Deleted** (`Listed 0 items`) |
| Cloud SQL instances | `mandivoice-db` (`asia-south1`, `POSTGRES_16`, `db-g1-small`, `10 GB PD_SSD`, `34.14.190.70`, deletion protection `True`, automated backups `False`) | **Deleted** (deletion protection disabled, then instance deleted; `Listed 0 items`) |
| Artifact Registry | `mandivoice-images` (`asia-south1`, `DOCKER`, `4,270,488,371` bytes / ~4.07 GB) | **Deleted** |
| Cloud Storage buckets | `gs://mandivoice_cloudbuild` (`US`, `122,438,809` bytes / ~116.8 MB Cloud Build source tarballs) | **Deleted** (`Listed 0 items`) |
| Secret Manager secrets | `mandivoice-database-url`, `mandivoice-market-api-key`, `mandivoice-migration-database-url` (values never disclosed) | **Deleted** |
| Custom IAM service accounts | `mandivoice-migrate@mandivoice.iam.gserviceaccount.com`, `mandivoice-runtime@mandivoice.iam.gserviceaccount.com` (0 user-managed keys each) | **Deleted** |
| Default compute SA user keys | `790504924495-compute@developer.gserviceaccount.com` (0 user-managed keys) | N/A (0 keys existed) |
| Compute Engine instances / disks / snapshots / IPs / forwarding rules / routers | `0` items each | `0` items |
| Cloud Build triggers / ongoing builds | `0` triggers (`asia-south1` & `global`), `0` ongoing builds | `0` items |
| Pub/Sub topics & subscriptions | `0` topics, `0` subscriptions | `0` items |
| API keys (`gcloud services api-keys list`) | `0` keys | `0` keys |
| Vertex AI endpoints & indexes (`asia-south1`, `us-central1`) | `0` endpoints, `0` indexes | `0` items |
| Logging sinks | Default `_Required` and `_Default` sinks only (no external sinks) | Default only |
| GitHub Actions workflows | None (no `.github/` directory) | None |

---

## 3. Billing Linkage & Project Lifecycle Verification

### Billing Unlink (Verified Independently)

Command run:
```text
gcloud billing projects unlink mandivoice --format=yaml
gcloud billing projects describe mandivoice --format=yaml
```

Verified output:
```yaml
billingAccountName: ''
billingEnabled: false
name: projects/mandivoice/billingInfo
projectId: mandivoice
```

Additionally, subsequent read calls to billing-gated APIs (`artifactregistry.googleapis.com` and `secretmanager.googleapis.com`) independently returned `403 PERMISSION_DENIED` with `reason: BILLING_DISABLED`.

### Project Deletion

After verifying `billingEnabled: false` and confirming `mandivoice` contained no shared dependencies, deletion was initiated:
```text
gcloud projects delete mandivoice --quiet
gcloud projects describe mandivoice --format=yaml
```

Verified lifecycle state:
```yaml
createTime: '2026-12-11T19:51:11.320Z'
lifecycleState: DELETE_REQUESTED
name: MandiVoice
projectId: mandivoice
projectNumber: '790504924495'
```

*(Note: GCP retains projects in `DELETE_REQUESTED` pending final purge for ~30 days. No other project in the account — including `causecall`, `kalki-triad-engine`, `kalki-triad-engine-514504`, `maheshkung-fu`, `gen-lang-client-0758596808`, `triagepilot-dev`, and the two default projects — was modified.)*

### Former Hosted URL Check

```text
GET https://mandivoice-app-u2ortcizsa-el.a.run.app/api/v1/health/live
→ HTTP 404 Not Found
```

---

## 4. Data & Code Preservation

- **Source code, migrations (`001`–`008`), docs, and screenshots:** preserved at pushed Git tag **`v1.0.0-hackathon`** (`61c2ec932c170098ad559da868b3550e24dc8093`). No Git history was rewritten.
- **Historical market dataset:** bundled locally under `data/snapshots/mandi-2026-11-29.jsonl.gz` (`85,008` bytes, 5,700 Agmarknet observations) + `data/snapshots/manifest.json` (`455` bytes, SHA-256 verified on import).
- **Credentials & production DB dumps:** no API keys, secrets, ADC files, or unsanitized user dumps were committed to GitHub.

---

## 5. Outstanding Charges & Follow-Up Billing Reconciliation

- This report confirms **future usage stops at `2026-12-18T19:55:27Z`** (`billingEnabled: false` and `lifecycleState: DELETE_REQUESTED`).
- **Previously accrued charges** from hackathon runtime (`mandivoice-db` `db-g1-small`, `mandivoice-app`, `mandivoice-images`, `mandivoice_cloudbuild`, and Google AI/Speech calls before shutdown) are separate from post-shutdown usage.
- This report does **not** claim the billing account balance is zero.
- **Recommended follow-up:** check Google Cloud Console → Billing → Reports filtered to project `mandivoice` (`790504924495`) after **24–72 hours** (to allow provider billing lag to settle) and confirm zero new daily spend after `2026-12-18`.

---

## 6. External Deployments / Blockers

- **GitHub Actions / external CI triggers:** None present.
- **Unresolved GCP blockers:** None. All identified chargeable resources were deleted before unlinking billing and requesting project deletion.
- **Other projects / accounts:** Not inspected or altered beyond confirming sibling projects remain `ACTIVE`.
