# Change and release checks

Use one sequential implementation owner. Before editing, identify the governing R2 clause, affected audit IDs, prerequisite modules and existing evidence. Trace the user action through UI, HTTP, authorization, typed interpretation, domain, SQL, response and history. Trace each requirement back to an executable check. Record a small counterexample or direct static proof.

Keep changes scoped. Search for the same defect in all callers, registries, runtime packages, migrations and clients. Preserve immutable terms, strict units, private fields, human authority and lock order. Test both the intended effect and absence of forbidden side effects.

1. Elephant review follows dependencies, packaged imports, startup, upgrade and existing data, role boundaries and transaction lifetimes.
2. Goldfish review challenges null, zero, ambiguous input, expiry after locks, stale versions, cross-account IDs, duplicates, cancellation, delayed results, reload, restart and concurrent requests.
3. Contract review checks methods, DTOs, schema constraints, deadlines, provider settings, failure outcomes and each card or tool discriminant at both ends.
4. User review exercises ordinary and off-script workflows, language and units, device and keyboard access, multiple pages, empty states, interrupted connections and fallback.
5. Release review examines the complete change, credentials, relevant unit, PostgreSQL, browser and packaged checks, and any outstanding dependencies. Correct findings and repeat affected checks. Label self-review and simulated inputs explicitly.

Update STATUS.md and DEFECT_REGISTER.md with actual evidence and outstanding dependencies. Inspect the staged diff and secrets before committing. Push the scoped branch, compare the advertised SHA, integrate reviewed changes without rewriting history, and verify the remote again. Record exact tested revisions and any dirty state. Keep private logs and recovery files outside Git. Keep required failures and missing checks visible. Main requires a protected workflow, all mandatory gates on the exact candidate and post-merge verification.
