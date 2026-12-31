# Historical PR #8 model experiment — superseded by memory-only release

This record describes an earlier branch and is not the current release, deployment recipe, test status or current tool inventory. The local-model path, related CI and 27th tool have now been removed. See DEPLOYMENT.md and RATE-PERFORMANCE.md for the current 26-tool release. Do not use these historical artifact references to re-enable inference.

Date: 2026-12-31. Base: `1e38c2add2b891f6b076ff7bfb6e85904231957a` on the existing draft branch. This is engineering evidence, not a production release or independent security certification.

## Test and tool status

- Baseline: 150 tests discovered, 149 passed, one real-model test skipped.
- Integrated run with an actual checksum-verified CPU model on loopback: **162 passed, 0 failed, 0 skipped**, 34.982 seconds. Includes the original previously skipped model integration test plus real authenticated MCP inference and streaming/cancellation/timeout recovery. Tests use generated local signing keys and disposable synthetic data. Production OAuth provider/end-to-end live data were not altered or tested.
- New authenticated MCP smoke test invokes the complete listed tool surface using disposable synthetic subjects. Each of the following non-inference tools passed its observed functional checks: memory_remember, memory_search, memory_list, memory_check, memory_update, memory_history, memory_graph, memory_handoff, memory_restore, undo_change, memory_delete, project_resume, project_run, chat_preview, chat_import, preference_feedback, privacy_scan, answer_review, prompt_review, compare_answers, what_if, document_check, undo_preview, proof_of_work, review_evidence, performance_report.
- The 27th tool, `brain_query`, passed explicit fail-closed testing without a model and actual authenticated MCP inference with the verified model. Quality is limited: a simple addition word problem failed. A successful protocol response is not evidence of generally reliable reasoning.

## Real independent inference

Publisher artifact: HuggingFaceTB/SmolLM2-360M-Instruct-GGUF Q8_0, Apache-2.0, revision `593b5a2e04c8f3e4ee880263f93e0bd2901ad47f`, actual downloaded SHA-256 `48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201`, 386,404,992 bytes.

Upstream llama.cpp CPU runtime release b13852, MIT, source revision `9bee005774b5366bc7c2c1202785b70b9169ec28`; archive SHA-256 `62927c0cfcea705df8f2186c2ccf180957b825a90ab811f158c3c24f7a341894`, executable SHA-256 `06d6df38e280f2738011c1e1a59dfae3064fcad57cfb5b4151944f5725a85cd0`.

Verified source and download URLs are in `model-build.example.env` and `scripts/fetch_verified_model_assets.sh`. We fixed a real SSE bug where a role-only llama.cpp delta had null content and valid streams failed; truncated streams now fail explicitly. The packaging recipe retains the official shared libraries beside the executable and verifies pinned artifacts. No binary weights, credentials or user memory are committed.

Actual integrated MCP calls (synthetic test account; one observed run; times are local HTTP handler plus inference, not production latency):

| Prompt | Actual output | Time / result |
|---|---|---|
| Reply with one short word: hello. | Hello | 0.425 s |
| Alice has two apples and buys three more. How many apples? | Alice has 2 apples. | 0.596 s; **incorrect**, expected 5 |
| Which is larger, 8 or 3? | 8 is larger. | 0.472 s; correct |
| Name of the synthetic review project, after explicitly saving Orion | The name of the synthetic review project is Orion. | 0.817 s; retrieved context used |
| Plants need what to grow? | Plants need water, sunlight, and nutrients to grow. | 11 real chunks, 0.643 s |

Cancellation after first chunk and intentional 0.01-second timeout both worked; later calls returned nonempty replies. Those recovery outputs were generic, not proof of reasoning quality. Separate measurement: model startup ~1.07 s; peak model process RSS 464,600 kB. The existing 500 MB service cannot safely accommodate this model plus Python and memory operations. Official 135M source weights were independently downloaded and verified, but conversion to an operational GGUF was not completed; no lighter model fit is claimed.

## Rate limits, performance, and capacity

Source: configurable process-local subject/global rate windows (defaults 12/minute and 120/minute) report MCP tool errors over HTTP 200; not HTTP 429. Read-only Railway edge-log check found zero HTTP 429s within the available full service log range. Actual local inference adapter has bounded retries for an upstream local HTTP 429; paid/cloud paths remain disabled. Host/OAuth or future provider limits remain independently applicable.

Implemented bounded, fair async admission for memory/workflow tools, separate model queue, nonblocking context retrieval and cancellation-safe permit retention without retrying uncertain writes. Existing transactional/auth/abuse and revision-bound cache behavior preserved.

Local synthetic final queue benchmark: 32 temporary subjects with 100 records each; 768 requests, 671 accepted and 97 deliberate overload rejections; immediate post-burst recovery passed. At 16 concurrent calls: 128/128 accepted, 69.73 accepted requests/sec, p95 406.12 ms. This is an isolated short-duration test with test-only raised quotas on a development machine, not sustained deployment throughput or 300,000-user capacity. The default global limiter averages 2 requests/sec across 60 seconds. Current SQLite-per-subject data, single-instance rate state, default 50 registered subjects and hard maximum 10,000 per instance still require a verified shared transactional data migration and distributed admission before horizontal multi-host operation. Do not receive production traffic on multiple unsynchronized SQLite replicas. See RATE-PERFORMANCE.md.

## Deployment gates and rollback

- GitHub CI was `action_required` with zero jobs at the base revision. A standard public-repo runner job is defined to fetch pinned assets, build the actual model-enabled container and execute isolated inference and MCP tests. Review and approve the new workflow run using GitHub's normal gate; no approval bypass or changed settings. No CI success is claimed.
- Docker / BuildKit are not available as a functioning local container builder: an attempted pinned rootless BuildKit launch was blocked by socket and filesystem constraints. The model-enabled Docker image is **not yet built/tested**. CI is the next verified build path.
- Railway has only the existing production environment, no established safe zero-cost staging capacity. No resources created, no additional spending, no production data, credentials, service, volume or endpoint modified. Production remains on main 1.8.0 while this PR is draft.
- Before staging, confirm budget and RAM, create a distinct environment **only when authorized and guaranteed within budget**, using new empty /data, distinct OAuth resource/client and encryption key, synthetic accounts. Validate model health/latency, OAuth authorization and isolation, data persistence through restart, all tools, performance and rollback. A 2 GiB local CI image test does not validate Railway's 500 MB service.
- Rollback staging to its previous known-good deployment while keeping its own volume/key. For production only after separate explicit owner approval, use the verified previous deployment of the memory-only image and preserve the existing production data/volume/key; do not revert to legacy secret URLs. No merge or production deployment until owner approval and all remaining gates pass.

**Readiness: not production-ready.** Real local model path and all local regression tests passed, but model quality, image build, CI, live staging and multi-host capacity still have explicit open gates.
