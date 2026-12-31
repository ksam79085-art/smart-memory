# Smart Brain Secure — deployment and verification

## Current behavior and evidence
The public MCP service preserves its 26 memory/workflow tools and adds `brain_query`, for 27 total. It uses OAuth bearer-token verification, encrypted per-subject SQLite databases, and per-subject/global rate limits. `Dockerfile.public` does not install llama.cpp or include model weights; its inference tool fails closed without a configured local engine. The optional `Dockerfile.local-model` requires supplied model and server artifacts, exact SHA-256 checks, and pinned source revisions. Cloud inference remains disabled.

The test suite runs against temporary stores and generated test signing keys; it does not read or migrate production records. Railway access is not available in this workspace, so staging has not been created or deployed. Keep production and its persistent volume untouched.

## 429, rate-limit, and capacity findings
The public MCP app does not set HTTP 429 for its own tool limits. `PublicRateLimiter` rejects tool calls as JSON-RPC `isError` responses over HTTP 200 and includes a calculated retry delay. Its defaults remain 12 calls/minute per OAuth subject and 120 calls/minute per process; tune them only after measuring the target service. Configure `SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE` from 1–1000 and `SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE` from 1–60000. `SMEM_TOOL_WORKERS` tunes blocking MCP handlers from 1–64 (default 2). These are process-local limits, not shared across replicas. Increasing them does not increase measured capacity or create distributed abuse protection.

`LocalModelEngine` handles an HTTP 429 returned by the local llama.cpp server with at most three bounded attempts and `Retry-After`/exponential backoff; after that, the MCP caller receives a local-model-busy error. The legacy `HybridRouter` can see provider HTTP 429s only when its optional cloud route is explicitly enabled; that path is not used by `public_server` and paid/cloud inference must stay disabled. A 429 from Railway, a gateway, or an external OAuth provider cannot be attributed from repository code; it requires the corresponding staging/provider request logs, which are unavailable here.

The MCP transport is stateless (`stateless_http=True`); there is no application session-count limit. `SMEM_MAX_USERS` controls persistent per-subject SQLite databases: default auto based on disk headroom, maximum 10000 for local storage. It is not a request/session quota. The current SQLite-per-user storage, directory admission scan, in-process locks, search cache, and process-local limits are single-instance architecture; they are not ready for 300,000 registered users or horizontally load-balanced replicas. No sustainable 300,000-user capacity can be claimed or safely configured without shared transactional storage, distributed rate limiting, capacity measurements, and a migration/recovery plan that preserves existing records. No load test at that scale was run.

## 1. Local verification
From the repository root, with the declared dependencies installed:
```sh
python -m unittest discover -v
docker build -f Dockerfile.public -t smart-brain-public:test .
```
Run model verification separately and only against the actual pinned artifact and actual llama.cpp process; mocked adapters are not model evidence.
When the optional model image has been built from verified artifacts and the actual local server is running, run the real inference gate with `SMEM_RUN_REAL_MODEL_TESTS=true SMEM_REAL_MODEL_ALIAS=smollm2-135m .venv/bin/python -m unittest -v test_local_upgrade.RealModelIntegrationTests`. It is skipped by default and has not passed in this environment.

The local synthetic `bench_search.py` run on 2026-12-31 exercised 10 authenticated test subjects, each with 100 records, and 60 concurrent in-process MCP search calls: mean 30.98 ms, p95 54.66 ms, max 58.06 ms. At 500 records, uncached search averaged 21.34 ms and repeated cached search averaged 6.59 ms. `bench_accounts.py` wrote and reread 1,000 temporary per-subject SQLite stores (49,152,000 bytes total) using two worker threads; this is not 1,000 simultaneous users. These development-host results do not establish Railway or production capacity and cannot be extrapolated to 300,000 users.

## 2. Optional, isolated model image (not validated)
The repository does not ship model weights, an inference binary, or checksum values. The official source host and available Railway CPU/RAM/storage capacity were not verifiable from this workspace; therefore `Dockerfile.local-model` is a build recipe, not a validated deployment artifact. `model-build.example.env` lists the required immutable inputs. Do not copy its placeholders into deployment configuration.

To prepare artifacts outside this checkout, obtain the source model only from the official Hugging Face model repository named in that template and llama.cpp only from `ggml-org/llama.cpp`. Review the pinned upstream license and model-card terms for the exact revisions. Record full immutable source commit IDs and calculate SHA-256 directly over the final quantized GGUF and compiled `llama-server`; do not trust a checksum from an unrelated mirror. Place only these files at `model-assets/model.gguf` and `model-assets/llama-server` (the directory is git-ignored). Build with `docker build -f Dockerfile.local-model --build-arg SMEM_MODEL_REVISION=<40-hex-revision> --build-arg SMEM_MODEL_SHA256=<64-hex-digest> --build-arg LLAMA_CPP_REVISION=<40-hex-revision> --build-arg LLAMA_SERVER_SHA256=<64-hex-digest> -t smart-brain-local:test .`. The Docker build verifies both artifact digests and embeds revision labels; the runtime verifies hashes again before launch. Model artifacts are immutable image contents, not a second persistent volume; keep the existing user-data volume mounted separately at `/data`. The image is intentionally not built or deployed without those actual artifacts and values.

Before any staging enablement, inspect the selected Railway staging plan and service limits for zero-cost eligibility, RAM, CPU, and storage. Measure peak memory and inference latency using the real image and model, and verify persistent model storage/restart behavior in a dedicated staging volume. Keep the model disabled if capacity or any required integrity/license evidence is unknown. Do not alter production variables, database, or volume.

## 3. Preserve OAuth, Auth0, and RBAC
Do not replace, weaken, or modify the existing production issuer, API/resource audience, callback settings, RBAC roles, encryption key, or production client. Tokens must continue to be signed RS256 tokens with the exact issuer and resource audience, valid timestamps, a verified subject, and the required memory scope. Mutation scopes are checked server-side; client requests cannot choose their role.

The separate cross-client auth commit adds optional `SMEM_OAUTH_CLIENT_IDS` for explicitly trusted full-access MCP client IDs. Review that patch and register/authorize each staging client in Auth0 before setting it. It does not accept client IDs from requests or relax issuer/audience/signature/scope checks. `SMEM_APPROVED_READ_CLIENTS` remains read-only. Same-subject clients share one database; different subjects remain isolated. Never map users by email.

For staging, create a staging-only OAuth application/resource configuration if the existing Auth0 setup requires it; use exact callbacks, authorization-code flow, S256 PKCE, correct audience, and the same scope/RBAC restrictions. Keep client secrets only in the Auth0/Railway protected configuration, never GitHub or chat. Generate a distinct staging encryption key and keep its recovery copy securely. Never rotate or reuse the production master key.

## 4. Isolated Railway staging (not yet configured)
Use project `renewed-determination`, service `smart-memory`, and create/select a dedicated staging environment. Before creating or starting any Railway resource, confirm the current plan has zero-cost capacity; stop if staging would incur a charge. Do not change production variables, deployments, OAuth clients, or volumes.

Staging must have a separate empty persistent volume mounted at `/data`, its own staging-only encryption master key, a staging resource URL/audience, and a staging OAuth client. Never mount, copy, or point staging at the production volume or production database. Use sample/test data only. Keep the existing OAuth issuer and RBAC policy unless a separate reviewed staging configuration is required; do not weaken issuer, audience, scopes, client validation, or PKCE.

Set staging-only variables (placeholders, not values):
```ini
RAILWAY_DOCKERFILE_PATH=Dockerfile.public
SMEM_PUBLIC_RESOURCE=https://<staging-domain>/mcp
SMEM_OAUTH_ISSUER=<real Auth0 issuer with trailing slash>
SMEM_OAUTH_CLIENT_ID=<staging OAuth client ID>
SMEM_PUBLIC_MASTER_KEY=<new staging-only 64 hex chars>
SMEM_PUBLIC_ALLOW_CLOUD=false
SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE=12
SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE=120
SMEM_TOOL_WORKERS=2
```

The default image has no inference engine or model artifacts. The repository does not contain a GGUF file or llama.cpp binary, and the official artifact and Railway capacity could not be verified in this environment. Do not set a model URL/hash from an unverified mirror, or advertise inference. To complete model enablement, verify the artifact license at the pinned official model revision, build and hash the model/server artifacts, then run real inference and measure peak RAM/startup/latency within the actual staging limit. Keep all paid/cloud settings false.

After staging configuration, deploy only to that staging environment. Verify health, authenticated tools/list and all 27 tools, user isolation with two test subjects, persistent storage across a staging restart, rate limits, and restart/rollback behavior. No staging access or Railway CLI is available in this workspace; these steps are instructions, not completed operations.

### Shared MCP clients
The service shares one memory source through authenticated MCP calls, not by reading or copying provider chat history. Different clients must authenticate with verified tokens containing the same user subject for shared memory; different subjects remain isolated. Explicitly approve each additional OAuth client ID in the reviewed allowlist configuration. `SMEM_APPROVED_READ_CLIENTS` remains read-only and requires explicitly shared namespaces. Do not accept client IDs from requests, infer identity from email, or map different subjects together. `memory_handoff`, `chat_preview`, and `chat_import` retain user-selection/consent checks. Claude can use this only where the account offers an MCP connector compatible with this server's OAuth/resource configuration; no native Claude memory-sync API is implemented or claimed.

## 5. Rollback and production gate
For staging rollback, revert only the staging deployment to its previous known-good image and retain the staging volume/key. Do not restore or mount a production volume. If staging data is disposable, leave it in place until the owner approves cleanup; this change never deletes it.

Production changes require a separate explicit approval after the PR review and staging checks. Do not merge or deploy this branch to production automatically. If approved later, preserve the current production volume, encryption key, OAuth issuer/client settings, RBAC, and backup path; deploy the reviewed commit and maintain a rollback target that uses the same production data format and key. Never roll back to an exposed or weaker-auth build.

Do not claim production readiness until TLS/OAuth, all 27 tool schemas, scope enforcement, two-user isolation, persistence, real inference (if enabled), resource usage, logging privacy, and recovery are verified on staging. Real inference and staging are not validated by this branch.

Official references:
- https://developers.openai.com/plugins/build/auth
- https://developers.openai.com/plugins/build/plugins
- https://developers.openai.com/plugins/deploy/submission
- https://docs.railway.com/builds/dockerfiles
- https://docs.railway.com/pricing/plans
- https://github.com/ggml-org/llama.cpp (MIT)
