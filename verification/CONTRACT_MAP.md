# MandiVoice Verification Contract Map — Final Freeze R2

Authoritative baseline:
- Repository `main` baseline SHA: `64d387ed8b92116ce3fd2c3b07bd819183c66bf4`
- Original Round 2 baseline SHA: `671cd4a123ef3f00619b7c7c76f0f1a387a3fd93`
- Final Alignment Branch: `test/v1-final-alignment`
- Authoritative Specification: `MandiVoice_V1_Final_Frozen.zip` (`V1.0 Final Freeze R2 | 2026-12-12`, SHA-256 `cd6a22ff5406a505cd6cd1b90ceae18fa3830a44c48339ff329d9d78b3bcf4ab`) — `D01–D08`, `C00–C19`, `C05.1/C06.1/C07.1/C09.1/C15.1`, and standalone `06_UI_UX_Design_and_Frontend_Handoff.txt`.

## Clause-to-Module & Obligation Mapping (70 Obligations Total)

| Clause / Gate | Summary Requirement | Verification Module |
|---|---|---|
| `C03` | Integer paise, whole-kg executable quantities, strict bool/float/negative/bounds validation, `MAX_QTY_KG=1_000_000`, `MAX_RATE_PAISE=1_000_000`, `MAX_MONEY_PAISE=1_000_000_000_000`, `Decimal` unit conversion, no fixed-pack optimizer | Module 1 (`verification/oracle/`) |
| `C08`, `G05` | Exhaustive vs deterministic `(max_qty, min_cost, min_lots, canonical tie-break)`, budget modes (`CAPPED`, `UNLIMITED`, `UNKNOWN`), `allow_multiple` modes, 3-bucket eligibility, quote/market isolation, non-mutating recovery previews, golden Fixtures A–D, candidate bound (`<=500`) | Module 1 (`verification/oracle/`) |
| `C09`, `D03`, `G02`, `T14` | Multilingual extraction verification (~42 transcripts across `en/hi/te/mixed`, Indian idioms, NFC + R2 deterministic reversible `verify_source_quote_r2`, negation preservation, ungrounded compound preview without mutation) | Module 2 (`verification/voice/`) |
| `C06`, `C07`, `D04`–`D07`, `C11`, `G01`–`G11` | 30 parameterized off-script mentor challenges (`CHAL_01`–`CHAL_30` incl. voice evidence/consent, history isolation, Google-only network outage, and loopback Orders/`My Plan`) | Module 3 (`verification/challenges/`) |
| `C08`, `G03`, `T15` | Genuine AGMARKNET provenance, freshness (`<=3d` recent, `<=30d` historical, `>=3` observations), exact `Decimal`, broad multi-commodity/state snapshot coverage audit (`audit_multi_commodity_snapshot_coverage`) | Module 4 (`verification/market/`) |
| `B16`, `C15`, `T01`, `T09` | Consolidated evidence reporting (JUnit/JSON ingestion, `verification_revision` vs `application_revision`, structured `observed_assertions`, HTML/Markdown escaping, canary redaction) | Module 5 (`verification/reporting/` & `verification/integration/evidence.py`) |
| `D06`, `C12`, `C13`, `C15.1`, `U01`–`U05`, `06_UI_UX` | 21 × 5 responsive viewports, WCAG 2.2 AA contrast tokens, two tiled profiles, 200% zoom, `My Plan`, committed-only `Orders`, `My History`, truthful async states without `FixtureBar` | Module 6 (`verification/responsive/`) |
| `D04`, `D05`, `C05.1`, `C06.1`, `C07.1`, `COMP-13`, `H01`–`H04`, `V01`–`V07` | Evidence-backed human voice authorization (consent separation, <=90s challenge TTL, <=10s/1MiB PG BYTEA, SHA-256, MediaRecorder MIME/codec, replay & manual/voice race, no combined submit+approve), persistent restart history & retention | `verification/integration/comp_assertions.py` & `history_voice_suite.py` |
| `D02`, `C10`, `C12`, `C14`, `P01`–`P03`, `AUTH-02`, `OPS-01` | Google Cloud-only runtime scan (zero AWS/Bedrock/Wispr/external tracing), capability pinning (`thinking_supported`), core resilience under AI/network loss, Secure cookie default + explicit local loopback-only HTTP exception, chosen-target deployment separation | `verification/integration/wishu_provider_suite.py`, `ops_security_load_suite.py`, & `auth_api_suite.py` |
| `OR-01..06`, `VO-01..08`, `CH-01..05`, `MK-01..06`, `EV-01..06`, `UI-01..09`, `RUN-01..04`, `T01..T18` | 44-item V2 Disposition Register (`CONFIRMED_FIXED`), T01–T10 alignment hardening, and 35 targeted adversarial mutants across all modules and R2 boundaries | `verification/DISPOSITION_REGISTER.json`, `verification/mutation_suite.py` |
| `G01`–`G11`, `H01`–`H04`, `V01`–`V07`, `U01`–`U05`, `P01`–`P03` | Complete 70-obligation fail-closed traceability matrix (`51` legacy + `19` R2 delta) with AST-verified `test_ref`s, dynamic denominators, and explicit `VERIFICATION_INFRASTRUCTURE_ONLY` / `APPLICATION_INTEGRATED` / `MANUAL_HUMAN` scopes | `verification/acceptance/obligations.json` & `verification/acceptance/matrix.py` |
