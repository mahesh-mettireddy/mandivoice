# Security Requirements Document

Authority: requirements `R-SEC-*`, `R-AUTH-*`, `R-AGT-05/06/12`, `R-TRD-02..05` and `design.md` §11. This file adds the threat model and verification mapping.

## 1. Assets
User credentials and sessions; commercial records (listings, offers, trades, receipts); integrity of approvals and inventory; audit trail; model files and provider data integrity; user privacy (location at district level, transcripts).

## 2. Trust boundaries
Browser ↔ `app` (untrusted client); `app` ↔ `llm` (internal, model output untrusted); `app` ↔ external providers (untrusted data); user ↔ user (counterparty free text untrusted).

## 3. Threats and controls
| # | Threat | Control | Test |
|---|---|---|---|
| T1 | Prompt injection through listing note, display name, market string, transcript causes unauthorized action | Free text never enters the instruction channel (P0 default); authorization in `Validator` and services; gated tools require tap; SYSTEM tool absent from catalogs | TC-SEC-01, TC-AGT-07 |
| T2 | Model hallucinates a quantity or price | Numeric grounding against transcript, drafts, tool results; approval card shows exact values | TC-AGT-05, TC-UI-04 |
| T3 | Model or client approves on behalf of a user | Approval only via authenticated `POST /decision` or `POST /trades/{id}/approve` with the hash; no chat path | TC-TRD-15 |
| T4 | Approval reuse after terms change; draft edited after the card was shown (time-of-check/time-of-use) | Trade terms immutable and approvals bound to `terms_hash`; pending actions bound to `args_hash` including the draft content hash; any draft change supersedes pending actions; mismatch → `TERMS_CHANGED` | TC-TRD-03, TC-TRD-04, TC-TRD-16 |
| T5 | Double commit, oversell, race | `BEGIN IMMEDIATE`, conditional UPDATE, unique constraints, idempotency | TC-TRD-05..08 |
| T6 | Horizontal privilege escalation (read or act on others' data) | `user_id` only from session; repositories require owner; enumerated isolation test | TC-AUTH-05 |
| T7 | Credential attacks and lockout griefing | Argon2id; throttling per (handle, IP) with a dummy verify for unknown handles, so a third party cannot lock someone out; registration and login rate limits | TC-AUTH-02, TC-AUTH-03, TC-SEC-03 |
| T8 | CSRF, login CSRF, session fixation, DNS rebinding | HttpOnly SameSite=Lax cookie, CSRF header, `Origin` check on all unsafe methods including login, session rotation, `Host` allowlist, same-origin, CSP | TC-AUTH-06, TC-AUTH-09 |
| T9 | SQL injection | bound parameters; static scan | TC-SEC-02 |
| T10 | Malicious or tampered model file | pinned revision + SHA-256 verification | TC-PLAT-04 |
| T11 | Market data poisoning or provider outage | provenance, bounds, plausibility warning; fallbacks; never claim "current" without date | TC-DATA-01..07 |
| T12 | Denial of service on ASR/LLM | upload size and duration caps, per-user and per-IP limits, LLM queue timeout | TC-SEC-03, TC-AGT-12 |
| T13 | Audit tampering | append-only triggers | TC-SEC-05 |
| T14 | Exposure of the LLM server | no published port | TC-SEC-06 |
| T15 | Privacy leakage via logs or cloud inference | no audio persistence; no transcripts at INFO; cloud off by default with disclosure and consent | TC-VOICE-05, TC-SEC-04, TC-SEC-08 |
| T16 | Impersonation of a counterparty by display name; hidden or confusable text (bidi, padding) on cards | handle shown beside the display name on approval cards and receipts; NFKC and case-folded unique handles; control and bidi characters stripped at write time; length caps; no identity verification claimed | TC-UI-04, TC-AUTH-01; limitation documented |
| T18 | Audit gaps: denials unlogged, audit written outside the transaction, loss on host crash | audit in the same transaction; denials audited; `synchronous=FULL` | TC-SEC-09 |
| T19 | Swapped quantity and price accepted because both numbers appear in the transcript | role-aware grounding; price unit must be explicit | TC-AGT-15 |
| T17 | Self-dealing or wash trades | `CHECK seller<>buyer` and service check | TC-TRD-13 |

## 4. Residual risks (accepted for the first release)
- No identity verification (no KYC, no OTP). Trades are records of agreement, not legal contracts.
- In-memory rate limits reset on restart.
- Single-process SQLite; no horizontal scaling.
- The keyless data mirror is a third party; integrity relies on its fidelity to data.gov.in.
- Passwords entered by a helper may be known to that helper.
- Browser microphone permission and HTTPS limits.

## 5. Data handling
| Data | Stored | Retention |
|---|---|---|
| Password | Argon2id hash | until account deletion (not implemented in P0) |
| Session | SHA-256 of token | 12 h idle / 7 d |
| Audio | not stored | deleted after transcription |
| Transcript text | in `messages` for the owner | until deletion (no deletion UI in P0) |
| Location | state and district | with profile |
| Provider records | `market_observations` | cache, public data |

## 6. Optional cloud inference (P2)
Off by default. If enabled: per-session consent switch, disclosure of what is sent (transcript text, tool schema, compact state), never audio, passwords or other users' data.
