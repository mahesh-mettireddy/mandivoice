# Private recorded-decision operations

Recorded review stays disabled without verified provider locales, a supported voice pair and a private AES-256 key. Manual review remains available. Use an operator-managed absolute key file outside source, archives and database storage. The file must contain exactly 32 random bytes and disallow group and other access. Configure VOICE_EVIDENCE_KEY_FILE on both the migration and application processes. In Compose use a private override with a read-only mount accessible only to the application UID. Preserve the key separately across restarts and backups. Replacing it makes old recordings unreadable. Never put it in a Git file or evidence report.

Stop writers and take a protected recoverable database backup before revision 006. The migration seals original bytes, review metadata and transcripts in a single transaction. It stops on missing keys with existing records, integrity failures or inconsistent transcripts. A database with no recordings needs no key to migrate. Never downgrade a populated evidence store to a plaintext reader.

The 30-day playback period begins at capture. The API verifies the owner, expiry, encrypted metadata, authenticated audio and original checksum, and audits access. SHA-256, identifiers, timestamps, consent linkage, outcomes and commercial ledgers still need protected database volumes and backup encryption. Use authenticated HTTPS for user traffic, with isolated loopback only for synthetic testing. Device, volume, network and backup controls require separate deployment evidence. No production encryption or deletion attestation is implied.

Only an authorized operator should run the commands below with the configured database and backend environment. They expose no HTTP maintenance endpoint. The database role and privileged operator boundary must be enforced by deployment permissions. Database owners can override triggers.

- Count eligible terminal attempts with `python -m adapters.evidence_retention`.
- Hold an attempt with `python -m adapters.evidence_retention --hold UUID`. A hold prevents cleanup and does not extend playback.
- After an authorized hold release use `python -m adapters.evidence_retention --release UUID`.
- Run `python -m adapters.evidence_retention --purge --limit 25` as a scheduled operator action. Repeat bounded batches until eligible count reaches zero. Resolve interrupted captures first through the owner review status check. Each hold or purge records an audit event.

Cleanup removes the stored recording, transcript and protected metadata from live rows. It preserves the decision, hash and commercial record. PostgreSQL vacuum, WAL, snapshots, replicas and backups have separate retention requirements. Verify them independently. No application worker or new storage service is required.
