# Private operator retention checks

Run maintenance against the intended database from the application environment with the same database configuration as the server. Verify the current database name privately first. These destructive maintenance commands are for authorized operators.

Optional conversation history defaults to 30 days. Set HISTORY_RETENTION_DAYS between 1 and 90 before collection. Each entry retains its own expiry. Search, retrieval and history resume exclude expired or cleared entries immediately. Historical cards retain the original results for inspection only. Resume reads a still-visible reference and checks ownership, task state and revision. Operational turn replay remains limited to five minutes for transcripts or thirty minutes for other responses.

Run a bounded cleanup daily, repeating until it reports zero rows. This also covers accounts that never return.

    python -m adapters.wishu_history --expire --limit 100

This clears dialogue text, original recognition, corrections, structured responses and conversational context. Identifiers and hashes remain for deduplication. Commercial agreements, recipient events, private drafts and separately retained decision evidence are independent. Previously expired replay results cannot be reconstructed if the original structured result has already been erased.

Keep production data out of development snapshots. A restored database must run retention and reapply any intervening deletion and hold records before users regain access. Confirm the private backup rotation and deletion schedule with the operator before deployment.

## Recorded decisions

Use the operator CLI inside the private environment. An interrupted voice capture can outlive the session. Before the daily purge, resolve expired leases in small batches. Review counts and repeat until no eligible rows remain. A concurrent transaction can defer an attempt to the next run.

    python -m adapters.evidence_retention --recover --limit 25
    python -m adapters.evidence_retention
    python -m adapters.evidence_retention --purge --limit 25

Recovery marks expired attempts interrupted without transcribing, approving or submitting anything. It clears only the matching pending binding. A hold blocks deletion even after expiry. Apply an authorized hold with `--hold ATTEMPT_UUID` and lift it with `--release ATTEMPT_UUID`. Purge removes the expired recording and metadata after 30 days, retaining the action outcome and audit events. This does not erase previous backups or certify physical storage erasure.
