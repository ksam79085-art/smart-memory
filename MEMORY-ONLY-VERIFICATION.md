# Smart Brain 2.1 Secure — memory-only release verification

Date: 2026-12-31. This report concerns the draft release branch based on `f475eb69aaf59743290480935b0b03737f9a2744`. It is not a claim that the candidate has been deployed to production.

## Original failure and evidence

- Live Railway remains on main commit `711516783aee82e9f4829b188523a1ff7c158ff9` and the memory-only 1.8.0 deployment. It uses `Dockerfile.public` with `python -m app.public_server`, one vCPU, 500 MB RAM and the existing mounted /data volume. No rate-related environment variables were configured on that deployment.
- In that exact revision, `public_server.py` runs a process-local sliding-window check in `principal()` after authentication: a global maximum of 120 calls per minute and maximum 12 per OAuth subject. The 13th call raises `ValueError("Rate limit reached; retry later")`. MCP returns this as a JSON-RPC tool error, not necessarily HTTP 429. The transport is stateless; no independent count of MCP sessions is imposed. The account/database storage cap is an unrelated capacity safeguard.
- Reproduced the supplied diagnostic exactly against the old source with generated test signing keys and disposable data: 12 consecutive memory_list calls passed, and review_evidence, the 13th, returned `Error executing tool review_evidence: Rate limit reached; retry later`.
- Railway's HTTP edge logs from 2026-12-30T11:45:00Z through 2026-12-31T11:48:00Z returned zero HTTP 429 events. This supports the application-limit diagnosis; it does not prove future provider quotas cannot occur. No production logs or memories were written or copied.

## Scope

The new release target is **26 memory/workflow tools only**. No independent model, model weights/runtime, Ollama/Qwen/llama.cpp inference, paid AI API, or external inference dependency is part of the public runtime. Host assistants handle reasoning. Existing legacy library compatibility code is not offered as a public inference endpoint. OAuth signatures, audience and scope enforcement, separate authenticated subjects, transactional data handling and bounded abuse prevention remain required.

All operational evidence below relates to temporary test data or the public repository's standard hosted CI. No paid resources or added billing were authorized or used. The production Railway service, volume, encryption key, OAuth config and endpoint have not been modified.

## Public submission

`plugin.draft.json`, `PUBLIC-PAGES.md` and `REVIEW-AND-DEMO.md` now describe the memory-only offering and five positive/three negative review cases. They are draft content, not proof of public submission or a completed recording. Final review still requires verified hosted policy/support/site links, retention approval, actual reviewer-accessible video, reviewer authentication and a supported release connection. No public publishing or production deployment before separate owner approval.

## Implemented and tested

- Replaced the hardcoded rolling user window with configurable bounded token buckets. Default capacity is 40 immediate calls per subject, replenished at 12/minute, and 120 immediate calls globally, replenished at 120/minute. Exact retry delay, atomic concurrent admission and bounded subject state. Explicit operator rate overrides retain the matching burst cap unless separately configured. The opt-in shared edge enforces one authoritative equivalent policy without stacking an independent process-local quota on each origin.
- Bounded async admission and cancellation-safe per-subject worker scheduling are retained; worker count decreases under memory pressure and recovers gradually. Revision-bound cache invalidation and subject isolation remain in place. Automatic disk admission preserves existing users under low space.
- Removed public brain_query, model-enabled Docker build recipes, model asset fetch scripts, model-specific CI and model-only tests; public, origin and staging images are memory-only. Set the public memory provider to memory-only and disabled embeddings/auto-generation. A regression sets legacy provider configuration and verifies public operations make no outbound inference call.
- Version 1.9.0 identifies the new candidate distinctly from live 1.8.0.

### Final local test results

The initial full candidate run had 152 passes and one dashboard regression still expecting 27 tools. Corrected that expectation to exactly 26 and asserted the inference tool is absent. Re-ran the complete suite: **153 Python passed, 0 failed, 0 skipped** (41.272 seconds), and **7 Node routing/shared-storage tests passed**, 0 failed or skipped. The 183-test baseline included 3 optional real-model skips and model-specific tests that are deliberately removed from the memory-only release. Existing memory, authorization, version-chain and queue tests remain.

Authenticated in-process MCP integration called and validated all 26 tools consecutively on the same disposable subject at default limits, and all 26 independently in each of three concurrent subjects, with isolation assertions. The image-source layout smoke test passed 31 consecutive calls on the same subject, confirmed exact public tool count, account isolation and unauthenticated rejection. The standard CI job additionally builds and exercises the actual memory-only image in a network-disabled container limited to 500 MB/one CPU; remote CI is pending at the time of this commit.

**All 26 covered:** memory_remember, memory_search, memory_list, memory_update, memory_history, memory_delete, memory_restore, memory_graph, memory_handoff, memory_check, project_resume, project_run, review_evidence, proof_of_work, prompt_review, answer_review, compare_answers, what_if, document_check, privacy_scan, chat_preview, chat_import, performance_report, undo_change, preference_feedback, undo_preview.

### Measured local load test

Repeatable test uses 32 temporary synthetic subjects, 100 records each, 128 authenticated memory_search calls at each concurrency and two workers. Test-only rate limits were raised to isolate queue behavior; no provider, production data or external network was used.

| Concurrent requests | Accepted/attempted | Accepted/sec | p95 ms |
|---:|---:|---:|---:|
| 1 | 128/128 | 39.95 | 57.66 |
| 2 | 128/128 | 28.30 | 223.09 |
| 4 | 128/128 | 41.00 | 185.90 |
| 8 | 128/128 | 21.29 | 752.75 |
| 16 | 128/128 | 36.49 | 807.87 |
| 32 | 56/128 | 26.75 | 1129.56 |

696 accepted, 72 bounded overload rejections, post-load recovery passed. These are short local timings on a development host; no production throughput or registered-user capacity is inferred. The stock global sustainable refill remains 2 calls/sec averaged over time; tune only after real measurements.

### Remaining release gates

No additional spending or production changes. The current single Railway instance remains resource-limited by CPU, RAM and persistent storage; hosting limits still apply. Actual live release OAuth, safe backup/restore on the existing volume, staging and production cutover are not established by local tests. Optional shared storage and gateway remain unactivated and require their own approved data migration, verified production configuration, privacy assessment and live two-host rehearsal. No unlimited or million-user capacity claim. Public release is not submission-ready until the missing reviewer materials and policy URLs are verified. Production merge/deploy requires explicit owner approval.
