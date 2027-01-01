# Experimental shared PostgreSQL storage for Smart Brain

This branch is an isolated prototype, not a production deployment or an automatic
migration. No live Supabase project, Railway volume or Render service is modified.
Do not merge or cut over until the owner accepts the verified migration and a
reviewed staging test. The current 26 memory tools and OAuth/RBAC behavior remain.

## Architecture

Both origins use the same private PostgreSQL DB as the authoritative encrypted
snapshot store. All 26 tools retain their existing SQLite logic using an
ephemeral decrypted per-subject snapshot locally. Each write performs
compare-and-swap on the DB version, commits once, and never automatically
replays an ambiguous write. Reads always fetch current PostgreSQL state. Missing,
corrupt or inaccessible authority fails closed, not an empty local fallback.
A global control row serializes snapshot writes and token bucket admission.
Each origin still has its bounded local worker queue. This is a deliberately
conservative low-volume test design, not efficient at large scale.

Per-subject DB identifier is keyed HMAC of issuer and authenticated OAuth sub;
every snapshot is AES-GCM encrypted with a per-identifier derived key and bound
to its identifier and version. Key stays on the server; no personal subject or
plaintext memory stored by Postgres. Identical shared DB is not sufficient:
both origins must agree on issuer, exact subject identity, master key, random
store ID, JWT permissions, and the canonical resource/client policy. Different
Auth0 connections can produce different subjects for the same email; do not
merge them by email. The separate read-only Claude test OAuth app/connection
must NOT be granted write access or connected to production memory as part of
this prototype. Use disposable accounts and a dedicated test store.

## Free-plan constraints

Supabase [official free pricing](https://supabase.com/pricing): 500 MB DB,
5 GB monthly egress, shared CPU and 500 MB RAM, up to two active free projects,
pause after a week of inactivity. This implementation conservatively limits
current ciphertext payloads to 128 MiB total, 100 stored subjects and 4 MiB per
subject. Physical DB/table/WAL/TOAST size and network transfer are extra and must
be monitored; these caps are not guarantees of free quota or user capacity.
Whole snapshots move on reads/writes, so egress can become the bottleneck.
Distributed defaults are 40 subject burst, 12/min sustained, 120 global burst
and 120/min sustained. Process-local override variables must be absent. Replica
failover does not increase provider quota. Supabase Auth MAU allowance does not
establish capacity for these Auth0 users.

## Operator-only isolated setup

1. In an existing approved free workspace/project, confirm billing and remaining
   quota. If no isolated free project exists, STOP. Never add a payment method
   or paid compute. Do not use an existing application's production database.
2. On a new isolated database, apply `supabase_schema.sql` once as its owner.
   It creates only private schema `smem_shared`, RLS policies and group
   `smem_runtime`. Do not expose it through Supabase Data API. Create a dedicated
   login with a securely generated password using the provider's supported
   database-role/credential workflow, then grant only `smem_runtime` with
   inheritance enabled. Do not use owner/postgres/service_role for service
   runtime. Use separate owner credential for schema/init only.
3. For IPv4 persistent origin use Supabase's shared session pooler, or supported
   direct connection where IPv6 works; see [connection docs](https://supabase.com/docs/guides/database/connecting-to-postgres).
   Require `sslmode=verify-full` and `sslrootcert` to a verified provider CA
   certificate. Never put either connection string, password, backup key,
   master key or token in source, logs, public config or chat messages.
4. Generate one stable random UUID for `SMEM_PG_STORE_ID`. For synthetic
   staging generate a fresh 32-byte hex master key; do not reuse production
   secrets or import real data. Use exact test issuer. Configure operator
   `SMEM_PG_ADMIN_DSN` only temporarily and run
   `SMEM_WRITES_FROZEN=true python -m app.postgres_admin init`.
   This inserts a binding once and cannot overwrite it. Wrong issuer/master/store
   ID fails closed at startup. Do not attempt initialization against any
   existing production schema.
5. Build `docker build -f Dockerfile.postgres .`; deploy only approved isolated
   free test origins. Set `SMEM_STORAGE_MODE=postgres-v1`,
   `SMEM_PG_DSN` (dedicated runtime login plus TLS),
   `SMEM_PG_STORE_ID`, `SMEM_PUBLIC_MASTER_KEY`,
   `SMEM_OAUTH_ISSUER`, `SMEM_OAUTH_CLIENT_ID`,
   `SMEM_PUBLIC_RESOURCE` (exact URL audience for that test origin)
   and `SMEM_MIGRATION_VERIFIED=true` after verified test setup.
   Do not set Cloudflare snapshot config or process-local rate overrides.
   This flag is not a substitute for migration verification.
6. Independently authenticate synthetic users on both; verify same-subject
   create/read/update/history/delete, distinct subject isolation, permission
   denial, CAS conflict, repeated calls and quota behavior. Real Supabase
   TLS/network, Auth0 login and cross-provider routing must still be verified.
   Actual outbound TLS verification is not proven by the loopback CI fixture.

## Data migration and rollback (do not run on production absent approval)

- Quiesce writes on EVERY origin. Keep existing volume unchanged, generate
  operator backup key and use original `snapshot_admin backup` command and
  isolated restore drill. Record encrypted archive counts/content digests.
- Preserve exact existing production master key, issuer, and authenticated
  subjects (using secret handling, no export to chat). On the new store, run
  `SMEM_WRITES_FROZEN=true python -m app.postgres_admin seed --archive PATH`
  with approved backup key and runtime credential; it only creates missing
  snapshots and compares exact bytes. It refuses newer/different remote copies.
- Verify counts, IDs, versions, history, user isolation, shared DB binding and
  credentials, and cross-origin synthetic mutations before changing any live
  routing. Any mismatch: stop, leave existing production volume and endpoint.
- Before allowing new writes, rehearse recovery to original format. After
  PostgreSQL accepted new writes, do NOT simple-switch to stale local SQLite.
  Freeze writes everywhere, export latest PostgreSQL snapshot using
  `SMEM_WRITES_FROZEN=true python -m app.postgres_admin export --archive NEW_PATH`,
  then restore the new encrypted archive into a different empty volume with
  existing snapshot_admin restore. Verify exact current counts/history and
  explicitly approve the rollback cutover. Keep old volume/archives until
  verified. The export uses the shared lock and AES-GCM verification; plaintext
  SQLite exists only in a private temporary directory, not the backup archive.
- Logical DELETE removes chain from latest encrypted snapshot as before. Physical
  database WAL, MVCC dead rows, backups and archived copies are not proven erased;
  retention/deletion policy must describe this limitation.

No public production listing or 300,000-user capacity is claimed. For reliable
horizontal scale beyond this test, plan a native normalized encrypted record
schema, indexed search and transactional version history, resource quotas,
pooling, recovery and data lifecycle monitoring.


## Optional gateway for two PostgreSQL-backed origins (isolated staging)

The dual-origin staging branch includes the current main backend fix and the
existing 26-tool surface. It adds a routing-only mode to the existing Worker;
no Durable Object storage is used in PostgreSQL mode. Set the Worker
`STORE_MODE=postgres-v1`, fixed HTTPS PRIMARY and SECONDARY provider origins,
a strong shared ORIGIN_TOKEN and the derived 64-character STORE_ID binding.
Use edge/wrangler.postgres.toml, never edge/wrangler.toml for this mode.
The Worker must have no STORE_TOKEN or MEMORY binding. On both origins enable
`SMEM_PG_GATEWAY=true` and set the same gateway-only SMEM_ORIGIN_TOKEN. Origin
readiness validates the actual shared database binding before forwarding.
The gateway cannot replay tools/call after an ambiguous response (including
writes); callers must verify current history before retrying. Auth errors and
rate limits never trigger replay. A bad or unreachable DB fails closed.
Neither direct origin accepts MCP without the gateway secret; the MCP app
still verifies signed OAuth permissions and canonical resource.

**Cutover prerequisites:** existing Railway free/trial pause must clear before
connecting its new release. Render Free is for testing, not a production SLA;
it can take around a minute to wake from idle, and the short gateway readiness
check may return 503 during that time. Retrying after wake-up is safer than
automatically sending an ambiguous mutating tool call twice. A new unified
HTTPS gateway URL requires a matching OAuth audience/client migration and host
connector reconnection; never loosen audience validation to accept the old
token. First use disposable accounts and a fresh test key with both origins
and actual provider-host network/TLS; only then plan a write freeze, backup,
version/ID match, and reviewed cutover. Keep existing production intact.

For hosted Supabase use the dedicated CA file downloaded from Supabase certificate distribution (https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt). SHA-256 fingerprint 807025AD50D4ED219D2C9C7D299C004F824EB00CF7F65AFEF607D07B72E6CAFA. Dockerfile.postgres includes this public CA; set SMEM_PG_CA_PATH=/app/supabase-root-ca-2021.crt, preserving sslmode=verify-full. Check certificate rotation before production use.

## Production cutover write freeze

The optional server-side SMEM_WRITES_FROZEN=true gate prevents mutations before any storage transaction while retaining authenticated reads and history. It is off by default. Deploy the explicitly frozen source only after the hosting provider accepts builds and migration staging is ready. A freeze is not a migration; verify freeze/read behavior, wait for the prior process to stop, then take a fresh consistent export. Preserve the old volume, use a separate production binding/auth resource, verify current record IDs/versions and rollback, then switch clients and enable writes on only one authoritative store. Never point production at the synthetic staging binding or remove the original deployment before verified host authentication and memory checks.
