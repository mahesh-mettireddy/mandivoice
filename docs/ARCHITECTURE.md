# Architecture Overview

Authority: `.kiro/specs/voice-to-deal/design.md`. All six diagrams live there:

| Diagram | Location |
|---|---|
| System architecture | design §2 |
| Agent lifecycle | design §4.1 |
| Transaction sequence | design §5 |
| Approval and trade state machines | design §6 |
| Database relationships | design §8 |
| Deployment | design §14 |

## One-page summary
```mermaid
flowchart LR
  U["User speaks or types"] --> ASR["ASR faster-whisper"]
  ASR --> AG["Agent: plan JSON from Qwen3 1.7B"]
  AG --> VAL["Deterministic validator"]
  VAL -->|"read or draft"| TL["Business tools"]
  VAL -->|"gated"| AP["Approval card, user taps"]
  AP --> TL
  TL --> DB[("SQLite")]
  TL --> CMP["Template composer"]
  CMP --> TTS["TTS Indic Tiny or eSpeak"]
  TTS --> U2["User hears answer"]
```

## Principles applied
- Model proposes, code decides. The model sees only its own data and returns constrained JSON.
- One write path: services inside SQLite transactions. The same services serve the agent and the REST routes used by cards.
- Humans approve each commitment. Trade commit requires both parties on identical terms and runs once.
- Truthful data: provenance and freshness on every price; unavailable data is reported.
- Progressive enhancement: market lookup works without models; cards work without the LLM; text works without the microphone.

## Failure behavior
| Failure | Result |
|---|---|
| LLM not ready | assistant replies "preparing"; cards and approvals work |
| ASR not ready or script mismatch | transcript not used; user can type |
| TTS not ready | text reply; optional browser voice |
| Market provider down | next provider, cache, snapshot, or explicit unavailable |
| Terms change mid-approval | approvals void; new card |
| Crash during turn | turn marked interrupted; no side effect replay |
| Crash during commit | SQLite rolls back; trade remains pending |

## What is not built
Payments, logistics, notifications, KYC, multi-node scaling, streaming ASR, cloud inference by default.
