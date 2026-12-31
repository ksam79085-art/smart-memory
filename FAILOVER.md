# Smart Brain shared storage and routing

The default deployment remains single-host SQLite. The opt-in shared mode uses one authoritative encrypted snapshot per subject on Cloudflare Durable Objects. Both origins run the same memory-only MCP service. A request opens a temporary local SQLite copy and deletes the temporary directory after the call. Successful mutations must commit the next version on the shared store before responding. A stale writer receives a conflict. If the store is unavailable, the server fails closed.

## Before any live change

1. Verify the default production deployment, volume and OAuth resource. Record its rollback revision outside the repository. Keep the original mount, keys and issuer intact. Keep the public service on its original deployment throughout the staging exercise.
2. Use a separate Cloudflare Worker namespace, synthetic issuer, synthetic identities and unrelated secrets for staging. Run the tests below and verify the cost controls for all providers. A successful staging probe is not authorization to move user data to another provider.
3. Build Dockerfile.origin on two isolated services. Dockerfile.staging instead starts a health-only listener following synthetic smoke tests. Never attach a production volume or OAuth configuration to this probe.
4. Configure the Worker in edge/ with the MEMORY binding from wrangler.toml. Set PRIMARY and SECONDARY to the HTTPS Railway and Render origin URLs without trailing slashes. The Worker accepts only their provider domains. Use separate randomly generated secrets (at least 40 characters each) for STORE_TOKEN and ORIGIN_TOKEN, mapped to SMEM_STORE_TOKEN and SMEM_ORIGIN_TOKEN on the origins. Keep them out of source and logs.
5. Configure matching SMEM_SHARED_URL, SMEM_PUBLIC_RESOURCE (the Worker URL with /mcp), SMEM_OAUTH_ISSUER, SMEM_OAUTH_CLIENT_ID, approved client configuration and SMEM_PUBLIC_MASTER_KEY. A new Worker URL changes OAuth audience and client endpoint. Preserve the old production endpoint until an approved routing and audience cutover is available. Do not allow multiple audiences by relaxing verification.
6. For production, freeze writes at the source. From a trusted admin environment with the mounted source and a private independent backup destination, run the backup procedure below. Do not use a source on an ephemeral host. Verify account counts, history and decryption in an isolated restore using the original issuer and master key. Store the backup key separately. No command in this repository sets up production side access.
7. Seed only a fresh namespace. Set STORE_ID on the Worker to the binding fingerprint printed by the seed command. Confirm both origins return that fingerprint on an authenticated readiness probe. Only after migration evidence and rollback verification set SMEM_MIGRATION_VERIFIED=true on both origins. Check authentication, storage, scope denial, memory-tool health, cross-origin edits, unauthorized access, and failure recovery with synthetic subjects before forwarding live requests.

## Offline commands

Use the package parent on the Python path, with the package directory named app. Supply a separate Fernet key as SMEM_BACKUP_KEY using the operator secret manager. Never paste key material into a terminal command, chat, or log. Set SMEM_WRITES_FROZEN=true only during an actual write freeze. Use a new archive directory each time.

```sh
python -m app.snapshot_admin backup /private/backup-01 --directory /data/public-users
python -m app.snapshot_admin restore /private/backup-01 --directory /private/restore-drill-01
python -m app.snapshot_admin seed /private/backup-01
```

The backup performs SQLite online copies, encrypts the snapshots and manifest, restores into a new temporary directory, checks integrity and counts records. A separate restore must target a new directory. Seeding refuses to replace a different or newer remote version. Preserve backup, master and login secrets independently of the volume.

## Recovery and limits

The Worker probes readiness before sending a call. When a probe fails it selects the other healthy origin with the same binding. Ambiguous writes, explicit authentication errors, application quotas and tool calls are never replayed. Refresh version history after a lost response. Requests share an authoritative token bucket enforced after OAuth verification: default per-account burst 40, refill 12/minute; global burst 120, refill 120/minute. The optional shared origins use this edge budget only, avoiding duplicate local rate limiting. Configure the SMEM_RATE_LIMIT_* environment variables on the Worker for shared mode, not on individual origins. The ready probe identifies the same storage binding, not a live tool or storage transaction. The Worker and shared store remain common dependencies. If their allowance is exhausted, service can stop.

Before cutover, rollback means routing to the untouched original instance. After shared writes begin, freeze writes and reconcile the latest shared versions before directing any traffic back to local storage. Never restore stale state over newer records. The current code does not automate that cross-store rollback. Full database snapshots have a 4 MiB size budget per subject. Do not use this design to claim capacity at 300,000 accounts.

## Checks

```sh
python -m unittest discover -v
node --test edge/test.mjs
python bench_public_load.py
```

Local shared-memory tests use two authenticated ASGI applications and a simulated transport. Worker tests exercise the routing code and SQL using Node SQLite. Neither substitutes for a live two-host rehearsal with a Cloudflare account.
