# Manual & External Verification Procedures

Procedures documented here cover frozen acceptance obligations that require human reviewers, authorized external environments, or isolated multi-context reviews and cannot be satisfied solely by automated Python unit tests.

## 1. Fluent Multilingual Native-Speaker Review (`OBL_MANUAL_NATIVE_SPEAKER_REVIEW`)
- **Primary Checklist:** [REVIEW_CHECKLIST.md](file:///C:/Users/Admin/Dev/MandiVoice/verification/voice/REVIEW_CHECKLIST.md)
- **Required Evidence Fields:** `tested_revision`, `reviewer_id`, `native_reviewer_id`, `locales_reviewed` (`hi-IN`, `te-IN`, `en-IN`, code-mixed), `uncertain_fixtures_resolved`, `review_date`, `status`.
- **Rule:** Never mark synthetic transcripts native-speaker verified without signed fluent human review.

## 2. Standalone GCP Infrastructure & Provider Feasibility Provenance (`OBL_MANUAL_GCP_PREFLIGHT`)
- **Scope:** Standalone GCP project (`mandivoice`), region (`asia-south1`), Cloud SQL PG16, Secret Manager, Artifact Registry, `gemini-3.5-flash-lite`, Google STT, and Google Standard TTS readiness checks reported completed by the founder prior to this verification mission.
- **Constraint:** Do NOT re-run paid cloud calls or provision infrastructure from this verification toolkit.
- **Integrated Requirement:** Passing standalone S0 preflight does NOT satisfy integrated C1 runtime provider/resilience acceptance (`OBL_WISHU_03`, `G03`, `G09`); integrated C1 evidence must be recorded separately once C1 lands.

## 3. Post-Deploy Cloud Run / Cloud SQL Smoke Procedure (`OBL_MANUAL_LIVE_DEPLOY`)
- **Procedure:** [DEPLOYMENT_CHECKLIST.md](file:///C:/Users/Admin/Dev/MandiVoice/verification/acceptance/DEPLOYMENT_CHECKLIST.md)
- **Rule:** Executed by release owner only after authorized deployment; never executed by this toolkit.

## 4. Independent Fresh-Context EGM & AI Council Reviews (`OBL_MANUAL_INDEPENDENT_EGM_AND_COUNCIL`)
- **Skills References:** `skills/mandivoice-egm/SKILL.md` and `skills/mandivoice-ai-council/SKILL.md`.
- **Procedure:** Must execute in genuinely isolated fresh agent/reviewer contexts without inheriting author reasoning context, comparing C1 implementation against frozen Part A G01–G11 and C03–C15.
- **Rule:** Self-review within the authoring session is NEVER reported as independent EGM or AI Council execution (`NOT_RUN`).
