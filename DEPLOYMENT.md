# Smart Brain Secure — deployment and verification

## Current behavior and evidence
The public MCP service exposes 26 tools and uses OAuth bearer-token verification, encrypted per-subject SQLite databases, and per-subject/global rate limits. `Dockerfile.public` is memory-only: it does not install llama.cpp, include model weights, or expose an inference tool. The local-model modules are not proof of a running model. Cloud inference remains disabled.

The test suite runs against temporary stores and generated test signing keys; it does not read or migrate production records. Railway access is not available in this workspace, so staging has not been created or deployed. Keep production and its persistent volume untouched.

## 1. Local verification
From the repository root, with the declared dependencies installed:
```sh
python -m unittest discover -v
docker build -f Dockerfile.public -t smart-brain-public:test .
```
Run model verification separately and only against the actual pinned artifact and actual llama.cpp process; mocked adapters are not model evidence.

## 2. Preserve OAuth, Auth0, and RBAC
Do not replace, weaken, or modify the existing production issuer, API/resource audience, callback settings, RBAC roles, encryption key, or production client. Tokens must continue to be signed RS256 tokens with the exact issuer and resource audience, valid timestamps, a verified subject, and the required memory scope. Mutation scopes are checked server-side; client requests cannot choose their role.

The separate cross-client auth commit adds optional `SMEM_OAUTH_CLIENT_IDS` for explicitly trusted full-access MCP client IDs. Review that patch and register/authorize each staging client in Auth0 before setting it. It does not accept client IDs from requests or relax issuer/audience/signature/scope checks. `SMEM_APPROVED_READ_CLIENTS` remains read-only. Same-subject clients share one database; different subjects remain isolated. Never map users by email.

For staging, create a staging-only OAuth application/resource configuration if the existing Auth0 setup requires it; use exact callbacks, authorization-code flow, S256 PKCE, correct audience, and the same scope/RBAC restrictions. Keep client secrets only in the Auth0/Railway protected configuration, never GitHub or chat. Generate a distinct staging encryption key and keep its recovery copy securely. Never rotate or reuse the production master key.

## 3. Isolated Railway staging (not yet configured)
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
```

The current image has no inference engine or model. The repository does not contain the GGUF file or llama.cpp binary, and this environment could not resolve the official model host. Do not set a model URL/hash from an unverified mirror, build an image that fetches an unverified artifact, or advertise inference. To complete model integration, first verify the artifact license and SHA-256 from the official model repository, pin the model revision and llama.cpp version, then run real inference and measure peak RAM/startup/latency within the actual staging limit. Keep all paid/cloud settings false.

After staging configuration, deploy only to that staging environment. Verify health, authenticated tools/list and all 26 tools, user isolation with two test subjects, persistent storage across a staging restart, rate limits, and restart/rollback behavior. No staging access or Railway CLI is available in this workspace; these steps are instructions, not completed operations.

### Shared MCP clients
The service shares one memory source through authenticated MCP calls, not by reading or copying provider chat history. Different clients must authenticate with verified tokens containing the same user subject for shared memory; different subjects remain isolated. Explicitly approve each additional OAuth client ID in the reviewed allowlist configuration. `SMEM_APPROVED_READ_CLIENTS` remains read-only and requires explicitly shared namespaces. Do not accept client IDs from requests, infer identity from email, or map different subjects together. `memory_handoff`, `chat_preview`, and `chat_import` retain user-selection/consent checks. Claude can use this only where the account offers an MCP connector compatible with this server's OAuth/resource configuration; no native Claude memory-sync API is implemented or claimed.

## 4. Rollback and production gate
For staging rollback, revert only the staging deployment to its previous known-good image and retain the staging volume/key. Do not restore or mount a production volume. If staging data is disposable, leave it in place until the owner approves cleanup; this change never deletes it.

Production changes require a separate explicit approval after the PR review and staging checks. Do not merge or deploy this branch to production automatically. If approved later, preserve the current production volume, encryption key, OAuth issuer/client settings, RBAC, and backup path; deploy the reviewed commit and maintain a rollback target that uses the same production data format and key. Never roll back to an exposed or weaker-auth build.

Do not claim production readiness until TLS/OAuth, all 26 tool schemas, scope enforcement, two-user isolation, persistence, real inference (if enabled), resource usage, logging privacy, and recovery are verified on staging. No inference/staging claims are made by this branch.

Official references:
- https://developers.openai.com/plugins/build/auth
- https://developers.openai.com/plugins/build/plugins
- https://developers.openai.com/plugins/deploy/submission
- https://docs.railway.com/builds/dockerfiles
- https://docs.railway.com/pricing/plans
- https://github.com/ggml-org/llama.cpp (MIT)
