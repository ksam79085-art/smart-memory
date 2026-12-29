# Smart Brain 2.1 — public-release implementation guide
Publisher intended: Sam Khan. Target: all supported countries. No plugin commerce. Cloud disabled by default.

## Scope and evidence
The GitHub connector confirmed `ksam79085-art/smart-memory` is currently public, read-only for this session (push permission false). Source was fetched at Railway's successful main deployment cc6e7fd3e4c948d2534df044c006c11b6b8dbf3a. Its original 30 tests plus the newer legacy-route test passed. The new public overlay was tested separately against those source files with generated test JWTs and model doubles. See both test logs. No live OAuth, actual inference, container build, real multi-user traffic or public review was executed. Nothing was pushed, deployed or published.
Existing Railway service has a 500 MB volume mounted at /data. Existing memory is not copied, migrated or erased. The new public-user data root is /data/public-users.
The old MCP shortcut used a bearer-equivalent secret in its URL; treat that as exposed. Do not paste, log, package or reuse it. Do not use the previously shared GitHub PAT. Revoke it now in GitHub Settings > Developer settings > Personal access tokens. Use normal signed-in Git authentication. Do not make the main repository public merely to give an assistant write access.

## 1. Copy the additive release branch
On a machine with authenticated Git, Python 3.12 and Docker:
```sh
git clone https://github.com/ksam79085-art/smart-memory.git
cd smart-memory
git switch main
git pull --ff-only
git switch -c release/smart-brain-public
# Copy all files from this kit's repo-overlay/ into the root of this checkout.
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
python -m pip install -r public_requirements.txt
python -m unittest -v test_hybrid_integration test_public_release
docker build -f Dockerfile.public -t smart-brain-public:test .
git status --short
git add public_auth.py public_memory.py public_model.py public_server.py public_requirements.txt test_public_release.py Dockerfile.public Dockerfile.public.dockerignore
git diff --cached --stat
git diff --cached
git commit -m "Add OAuth-isolated public Smart Brain MCP release"
git push -u origin release/smart-brain-public
```
Open a PR in GitHub, base main, compare release/smart-brain-public. Do not merge until reviewed and approved. Check each staged file for secrets or databases. Existing modules are untouched. The public entrypoint exposes the seven tools; legacy CLI and API remain in source, but are not publicly mounted by this new process. Never deploy both old shared-owner access and public OAuth to the same user database.

## 2. Configure actual OAuth (proposed free Auth0 tenant)
* Create an Auth0 Free tenant only if eligible without paid add-ons. Create an API with identifier EXACTLY https://smart-memory-production.up.railway.app/mcp, signing algorithm RS256. Use the exact API identifier as token audience and MCP resource.
* Add API permissions memory:read, memory:write, memory:delete. Enable RBAC. Create roles Viewer (read), Editor (read+write), Owner (read+write+delete). Never grant cross-user admin access; every role is scoped to its own subject. For a normal public account use Owner on its own memory; arrange automatic trusted role assignment in Auth0 or a verified signup flow. No client can choose its role by tool argument. Set default audience if required to issue API access tokens for the MCP resource. Do not enable client-credentials grant. Add model:cloud only after a separate privacy/provider approval, not by default.
* Create a regular web OAuth application, authorization-code grant, S256 PKCE, client_secret_basic (or select actual supported method and update manifest). Use the exact callback URLs displayed by the OpenAI developer portal for the client you're setting up; use no wildcard redirect. Configure allowed callback/logout URLs and consent appropriately. Check the authorization server discovery metadata advertises S256 and supports the MCP resource parameter; run real login on the exact audience. Auth0 setup is a proposed design, not a verified tenant; if resource support or scope issuance fails, stop and resolve per current provider/OpenAI docs. Do not bypass audience verification.
* Public client ID is not an API key. Save the OAuth client SECRET only in the portal's secure credential field, not GitHub, ZIP or chat. Access tokens must be signed RS256, correct issuer, exact resource audience, intended client (azp), current timestamps and memory:read. Scope checks for mutations are on server.
* Generate a separate encryption master key locally: `python -c "import secrets; print(secrets.token_hex(32))"`. Paste generated value only into Railway's protected variable field. Keep a secure offline copy, never in GitHub. Losing/rotating it without migration loses the ability to locate/decrypt public memory. Do NOT rotate this master key during URL rotation.

## 3. Railway setup and safety gate
On the existing service, review Settings, source, current deployment, usage, volume and resource limits. No paid plan or API key without approval. Free plan has limited credits, 0.5GB RAM/1 vCPU and 0.5GB volume per service; a small CPU model may still exceed memory or latency limits. Keep one replica/worker; do not turn billing on. Run a local/staging Docker build and test before changing production; never create a second charged service inadvertently.
Set these variables (placeholders are instructions, not values):
```ini
RAILWAY_DOCKERFILE_PATH=Dockerfile.public
SMEM_PUBLIC_RESOURCE=https://smart-memory-production.up.railway.app/mcp
SMEM_OAUTH_ISSUER=<real Auth0 issuer with trailing slash>
SMEM_OAUTH_CLIENT_ID=<actual Auth0 client ID>
SMEM_PUBLIC_MASTER_KEY=<generated 64 hex chars>
SMEM_PUBLIC_ALLOW_CLOUD=false
```
Use existing /data mount. Do not set SMEM_DB to a user database; public entrypoint selects its own file. Clear custom Start Command so Docker CMD runs. Health check path /health checks API liveness ONLY. Dockerfile downloads pinned llama.cpp server/model into image; the model does not use volume space. Verify model download hash/license, Docker build, CPU memory, restart behavior, actual output and response time first. Model is SmolLM2-135M-Instruct Q4_K_M, a very small pretrained CPU model, not your own trained model, not equivalent to a large frontier model. The local loopback listener is not internet-exposed. Query length <=800 chars, output max 64 tokens, one concurrent generation; service rate cap 12 tool calls/min per subject, 120/min globally, max 50 user DBs, 1024 SQLite pages/DB (~4 MiB at 4KiB pages, excluding temporary WAL). A full database or exhausted budget must fail closed. Existing data uses separate storage overhead; measure volume occupancy.
On approved PR merge and approved Railway change, deploy using that exact commit. Verify Railway log reports Dockerfile build and actual health, then test real OAuth via portal. Keep old deploy rollback available only until safe cutover; do not roll back to an exposed capability URL. Never expose /v1 or previous secret-path entrypoint in public build.
Local model router calls real llama-server HTTP. Existing HybridRouter performs bounded retries, error detection, cooldown, fallback to authorized eligible provider; no fake answer. Process liveness is not inference readiness: if local model fails, see tool error. A crashed model requires controlled service restart; no untested automatic infrastructure repair. Validate local real inference with two varied prompts and provider=local-smollm2, not stub. Force local failure in staging; confirm generic error and recovery after restart. Complex task goes cloud-first only when all of global enable, OAuth entitlement, user explicitly allow_cloud=true, privacy=public, and secret heuristic pass. Cloud never receives retrieved memory context; heuristic cannot guarantee a prompt is free of PII. No cloud use initially. Option later: approved Gemini free-tier key+model in Railway Variables, SMEM_PUBLIC_ALLOW_CLOUD=true and model:cloud entitlement. Confirm provider terms, no billing, consent and revised policy before changing; do not ship key, paid fallback, or unlimited promises.
Model credits/quality cannot be guaranteed for public demand. If model fails free-tier limits, keep private test status and defer publication; do not silently enable paid service.

## 4. Cutover and last-step credential rotation
1. Confirm real OAuth discovery at https://smart-memory-production.up.railway.app/.well-known/oauth-protected-resource/mcp. Verify unsigned, expired, wrong audience, wrong client JWT rejected; role and cross-user tests with two real demo accounts. Verify authenticated tools/list and all seven tool schemas/annotations; confirm storage persists after restart and old DB untouched.
2. Confirm real local brain_query works. Run positive and negative review cases. Confirm scope escalation and failure behavior. Check logs contain no prompts, tokens, URLs containing credentials or memory. Setup production monitoring, request-size/rate enforcement at ingress, resource and abuse caps; verify actual free plan.
3. With Sam's approval cut over this service to OAuth-only /mcp and revoke/remove SMEM_MCP_PATH_SECRET and legacy SMEM_AUTH_TOKEN and legacy public route configuration; remove old secret-bearing references from app settings and approved administrative systems. Do not replace it with another secret URL. No destructive volume change. If rollback required, use a secured build, not the exposed old shortcut. Verify old capability route returns 404/401 and no unauthenticated memory access. Do not leak the old path in logs or screenshots. Revoke exposed GitHub PAT immediately independent of cutover. 
4. Finish security/privacy gates: verify TLS, auth-provider settings, private support contact, private subject deletion workflow with verified identity, backup retention/disposal, log retention, abuse process, key recovery, model license/attribution, provider terms, actual resource limits, reviewer account. No claim of production readiness until these pass. Account deletion must remove the user's entire DB and associated IdP account after verified request, without touching other users; no generic cross-user admin endpoint is exposed.
5. Publish static policy/terms/support/website pages on a controlled free static website (e.g., separate GitHub Pages public support repo; do not publish application secrets). Ensure each is accessible without sign-in. Public Issues can be used for non-sensitive bug reports only; keep a private authenticated request/contact channel for deletion. The main repo is currently public but issue page wasn't verified; if you plan to make it private, create a separate public support repo instead. Replace pending fields in publication drafts before hosting.
6. Prepare reviewed demo using sample data only. Build the final submission ZIP with the script after all URLs, icon, demo and OAuth settings are verified. Upload via Developer Portal > Plugins > Upload new or existing plugin; select verified individual Sam Khan. Set real OAuth secret in secure connection workflow, scan tools, verify test results, reviewer sign-in, country selection, no commerce and attestations. Submit for review only when owner authorizes; after OpenAI approves choose Publish. No guarantee of acceptance.

Official references:
- https://developers.openai.com/plugins/build/auth
- https://developers.openai.com/plugins/build/plugins
- https://developers.openai.com/plugins/deploy/submission
- https://docs.railway.com/builds/dockerfiles
- https://docs.railway.com/pricing/plans
- https://github.com/ggml-org/llama.cpp (MIT)
- https://huggingface.co/backpack-run/SmolLM2-135M-Instruct-GGUF (verify upstream Apache-2.0 attribution and redistribute license/notice with final image)
