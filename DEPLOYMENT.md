# Smart Brain Secure 1.9.0 — memory-only deployment preparation

The public MCP exposes exactly 26 memory and workflow tools. No local model, inference route, model-enabled image or AI API key is needed. The original OAuth issuer, resource, client IDs, scopes, encryption key and database format must remain unchanged. This branch provides code and local tests, not a deployed production update.

## Existing Railway endpoint and data

Keep the current Railway MCP URL, service, production environment and /data volume. Use Dockerfile.public. Do not migrate, recreate, replace or erase the volume; the single-origin default is local SQLite in /data/public-users. For a staging rehearsal separate the environment and mount a new empty volume with synthetic accounts, a distinct OAuth audience/client and a newly generated encryption key. Confirm actual zero-cost capacity before provisioning. No production deployment or additional spending is authorized by this documentation.

Required service variables remain:

```ini
RAILWAY_DOCKERFILE_PATH=Dockerfile.public
SMEM_PUBLIC_RESOURCE=https://<existing-canonical-domain>/mcp
SMEM_OAUTH_ISSUER=<existing-issuer>
SMEM_OAUTH_CLIENT_ID=<existing-client-id>
SMEM_PUBLIC_MASTER_KEY=<existing-protected-secret>
SMEM_STORAGE_MODE=local
```

These examples are placeholders, not replacement credentials. Keep existing optional approved-client/read-only namespace settings. Do not print secrets. Any old model variables are unused by this public entry point and no model processes are started; never install an inference Dockerfile (it is removed).

## Rate admission and resource protection

Default token buckets accept 40 calls per authenticated subject in an immediate burst, replenishing at 12/minute, and 120 calls service-wide in a burst, replenishing at 120/minute. Failed admission never consumes quota. Exact retry guidance accounts for the larger subject/global deficit. Explicit old rate environment variables keep their configured burst equal to rate if no separate burst is specified; set the new burst variables only after validating capacity.

```ini
SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE=12
SMEM_RATE_LIMIT_SUBJECT_BURST=40
SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE=120
SMEM_RATE_LIMIT_GLOBAL_BURST=120
SMEM_TOOL_WORKERS=2
SMEM_TOOL_QUEUE_SIZE=16
SMEM_TOOL_PENDING_PER_SUBJECT=4
SMEM_TOOL_QUEUE_WAIT_SECONDS=5
SMEM_MAX_USERS=auto
```

Defaults are process-local, bounded and measured only in local tests. Adaptive worker admission reduces available workers under memory pressure and restores them gradually. Existing cache, transaction, OAuth/RBAC and stale-write protections remain. Internal limits produce MCP tool errors over HTTP 200, not edge HTTP 429; external platform quotas still apply. Local account storage admission preserves existing records and declines new databases if conservative disk growth budgets are unavailable. No unlimited/300,000-user capacity is claimed.

Shared mode remains opt-in: see [FAILOVER.md](FAILOVER.md). There is one authoritative edge rate bucket and no second process-local rate limit in shared mode. Never enable shared mode or change the canonical OAuth resource without reviewed migration/rollback, approved cutover and tested provider capacity. No shared resources have been provisioned by this change.

## Verification before any deployment

```sh
python -m unittest discover -v
node --test edge/test.mjs
docker build -f Dockerfile.public -t smart-memory:memory-only .
docker build -f Dockerfile.staging -t smart-memory:synthetic-staging .
docker run --rm --network none --memory 500000000 --memory-swap 500000000 --cpus 1 smart-memory:synthetic-staging
```

The synthetic image executes disposable signing-key, memory, rate, queue and failover tests, then exposes only /health. It is not an authenticated review service. The public image must have no local model runtime/weights, no model assets fetched, no external model API credentials and exactly 26 advertised tools. Compare response behavior and encrypted data persistence on a separate approved staging environment with generated test users. Verify protected resource metadata, authorization, role/scope checks, isolation, version history, deletion preview, import consent, and cache invalidation. Check memory, CPU, storage, response latency, normal overload responses, and recovery; never auto-retry an ambiguous mutation.

Production readiness requires CI and staging checks, verified backup/rollback, privacy and policy review. Request explicit owner approval before merging and deploying production. Roll back only to the preceding trusted public image while retaining the same production OAuth configuration, key and volume. Never restore stale data over newer records or revert to legacy secret URLs.
