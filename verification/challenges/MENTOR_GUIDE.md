# MandiVoice Mentor Off-Script Challenge Guide

This guide explains how mentors and evaluators can test MandiVoice with arbitrary, unscripted values without relying on a hardcoded demo script.

## Rules

1. **Change any numbers freely:** Replace quantities (`requested_kg`, `stock_kg`), asking prices (`rate_paise_per_kg`), and private budgets (`budget_paise`). Module 1's oracle recomputes expected allocations and shortfalls from first principles.
2. **Test isolation and refusal:** Inject a unique private budget canary (e.g., `₹13,793`), attempt cross-account reads, dismiss vs. reject proposals, and try voice-only authorization.
3. **Check bilateral agreement invariants:** First approval must stay `PENDING_OTHER_PARTY` with zero stock deduction; only the second independent approval on identical immutable terms commits atomically.
4. **Distinguish validation from execution:** Use `python -m verification.challenges.evaluator --cards` to print challenge cards and `--gate G05` or `--role BUYER` to focus on specific flows. Live execution remains `NOT RUN` until tested against a running C1 instance.
