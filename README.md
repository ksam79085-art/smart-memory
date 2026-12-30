# Smart Brain 2.2 — free-limit candidate (not deployed)

Existing production: ksam79085-art/smart-memory, main. Railway smart-memory, 500 MB RAM/1 vCPU limit, /data persistent volume, canonical OAuth /mcp.
This upgrade is a draft. It uses the existing 135M model plus a 360M candidate, not newly trained weights.
The 360M Q4_K_M model file is approximately 271 MB; actual runtime memory includes code, prompt cache, and buffers. Selection is conservative based on cgroup headroom. Runtime fit and model quality have not been verified on Railway. No paid upgrades or API calls were enabled.

Changes:
- public_model.py: retained deterministic calculator, profile-specific local inference, bounded longer output and honest length-limit indicator.
- local_model_runtime.py: starts a single loopback worker, checks available memory, polls readiness, and falls back to lite at startup if feasible. If neither fits, memory and calculator still work. An inference-time OOM remains possible; this is not an automatic runtime recovery guarantee.
- public_server.py: selects one profile at startup, cleans up process, preserves auth, data path, seven tools, and scopes; encourages host reasoning with authorized retrieved facts, distinguishes compact local model from host assistant.
- hybrid_router.py: configurable bounded timeouts; unchanged default behavior for existing callers.
- Dockerfile.public / Dockerfile.public.dockerignore: two pinned GGUF model files, explicit allowlist, model notice and Apache license.
- test_local_upgrade.py: mocked runtime selection/failure, inference contract, calculator, timeout/length checks. The actual model binary and container were not tested.
- MODEL-NOTICE.txt: attribution and limitations. Retain with the source.

Baseline GitHub blob SHAs:
public_model.py 04bd244d8490902bc5ce9e8e333b414799747537
public_server.py f2a6847127b64a3797c8e94f833009d9f7ecfa30
hybrid_router.py 799b2fe79c2ef1f009e32025368a500c4804876e
Dockerfile.public bb2b5de1409b79f9ddce4e30f4c1fe02aab9f527
Dockerfile.public.dockerignore 37152d3ff5afb769c942ade241229e04664118f4

Deployment plan: apply all repo-overlay files to a single review branch from the verified base, run the existing tests and candidate tests, validate container build and actual 500 MB runtime in a non-production trial before merging, verify persistent backup and keep same /data volume and OAuth credentials. Never change the encryption key. Do not deploy individual changed files separately. No image building or inference executed in this environment; no Git push, deployment or public submission was performed. Production is still on the previous working release. Rollback to the previous verified secure release if the pilot fails. SMEM_LOCAL_MODEL_PROFILE=lite opts out of 360M, auto is default; no cloud changes. Do not raise Railway limits without the owner's approval.

Live acceptance: test memory CRUD and isolation with authorized test namespace/users; check model identity, complete and relevant responses on unseen prompts, latency, memory peaks, no unauthenticated access, and cost. A PASS from mocked tests is not evidence of model intelligence. 360M is a modest open model, not ChatGPT-level.
