# Public MCP workload admission and local capacity evidence

## Current 429 / session boundaries

The public API's authenticated sliding-window limits default to **12 tool calls per subject/minute** and **120 per process/minute**; internal enforcement returns an MCP `isError` over HTTP 200 with calculated retry delay, not HTTP 429. These configurable limits remain legitimate abuse protection. An HTTP 429 from local llama.cpp is handled by bounded retries in the separate inference adapter. External Railway, OAuth, gateway, or host quotas cannot be attributed by repository code alone; use provider/request logs. The legacy cloud path remains disabled.

The MCP transport is stateless. There is no application session-count limit. Local admission defaults to auto with an 8 MiB growth budget per account and 32 MiB of reserved space. Explicit numeric operator limits still apply up to 10,000 stores. Worker concurrency halves below 48 MiB of available memory and recovers gradually above 96 MiB. Shared mode has additional global limits documented in FAILOVER.md. This is not measured concurrent capacity. Keep the existing storage format, encryption, production volume and authentication unchanged until a separately approved migration is verified.

## Bounded admission (new in this patch)

All synchronous public handlers execute off the event loop under a bounded async queue. Requests for the same authenticated subject acquire a subject permit **before** taking a worker, avoiding worker starvation while a user's SQLite lock is held. Other subjects can use remaining workers. Excess pending calls and wait timeouts fail promptly with an MCP tool error and retry guidance. The queue releases permits after success, failure, timeout and cancellation. Running synchronous writes are never abandoned or automatically retried. Existing transaction and stale-write protections are unchanged.

The local model has a separate bounded one-worker inference queue; contextual memory retrieval is offloaded through the memory queue, so generating a reply cannot monopolize memory worker threads. This layer does not bypass existing per-subject/global rate checks, authorize new clients, implement inference itself, or retry ambiguous mutations.

Configuration (all validated on startup, no production values changed):

| Setting | Default | Allowed |
|---|---:|---:|
| SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE | 12 | 1–1000 |
| SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE | 120 | 1–60000 |
| SMEM_TOOL_WORKERS | 2 | 1–64 |
| SMEM_TOOL_QUEUE_SIZE | 16 waiting | 1–1024 |
| SMEM_TOOL_PENDING_PER_SUBJECT | 4 active+waiting | 1–128 |
| SMEM_TOOL_QUEUE_WAIT_SECONDS | 5 | 1–60 |
| SMEM_MODEL_QUEUE_SIZE | 4 waiting | 1–64 |
| SMEM_MODEL_PENDING_PER_SUBJECT | 2 active+waiting | 1–16 |
| SMEM_MODEL_QUEUE_WAIT_SECONDS | 5 | 1–60 |

Tune explicit operational capacity using verified resource measurements; do not remove provider or abuse limits. Existing revision-bound per-account search cache is preserved, never stores user text, and invalidates on mutations. Cache, per-subject mutexes, queue and rate windows are still process-local.

## Load benchmark (local, temporary test keys/data)

Command: `python bench_public_load.py`. This measures authenticated in-process MCP HTTP and memory_search with 32 synthetic subjects and 100 records each. The test app used 2 worker threads and 16 waiting slots. Its rate settings were increased **only in the disposable test app** to isolate queue performance without obscuring results behind the default rolling limits. No remote service, real user, cloud model or Railway resource was used.

| Concurrent requests | Accepted / attempted | Accepted/sec | Accepted p50 ms | Accepted p95 ms |
|---:|---:|---:|---:|---:|
| 1 | 128/128 | 48.16 | 17.68 | 37.08 |
| 2 | 128/128 | 53.37 | 33.76 | 68.47 |
| 4 | 128/128 | 34.26 | 96.96 | 263.05 |
| 8 | 128/128 | 63.13 | 100.15 | 276.48 |
| 16 | 128/128 | 50.96 | 258.49 | 632.80 |
| 32 | 46/128 | 18.15 | 1086.55 | 1708.34 |

At 32 concurrent, 82 calls were rejected by bounded queue admission. The first post-load request succeeded. Results are a single local run on a shared development machine (other tests were running), not sustained production capacity, a provider SLA, or a 300,000-user test. Peak observed accepted throughput is not an advertised capacity. Default global quota remains 2 calls/sec averaged across 60 seconds, unless an operator raises it based on staging evidence.

## Horizontal scaling gate

The current deployment is **single-instance**: SQLite stores live on one volume, locks/cache and quotas are local. A multi-host replica or load balancer in front of independent SQLite copies would split the user's data and abuse budget. No such replica should receive production traffic.

Before horizontal load balancing: add a shared transactional store (preserving subject-derived encryption, namespace and exact version-chain semantics); build and test a versioned migration from an isolated copy, verify row/checksum counts and rollback without production writes; implement shared per-subject and service-wide rate/lease coordination; prove idempotency and stale-write protection under cross-instance concurrent writes; route only within each provider's legitimate published capacity; add health/readiness and monitored backpressure; benchmark CPU, RAM, disk, model inference and p95/p99 latency with realistic traffic in isolated staging. Separate registered-user count, active users and arrival-rate measurements. Existing user cap must not be raised blindly. No production migration or provider resources were provisioned by this patch.

### Final cancellation-safe revision: second local run

A raw task cancellation probe revealed that releasing the slot before a running
mutation thread completed could temporarily break the concurrency bound. The
revised queue retains the permit until the thread terminates. Six queue-specific
regression tests passed, including this cancellation case. The same load command
was rerun on the revised queue, with 671/768 accepted and 97 bounded rejections;
an immediate post-burst request succeeded.

| Concurrency | Accepted / attempted | Accepted/sec | Accepted p95 ms |
|---:|---:|---:|---:|
| 1 | 128/128 | 70.98 | 32.65 |
| 2 | 128/128 | 49.68 | 79.56 |
| 4 | 128/128 | 43.35 | 205.88 |
| 8 | 128/128 | 39.68 | 409.50 |
| 16 | 128/128 | 69.73 | 406.12 |
| 32 | 31/128 | 31.40 | 863.45 |

These are synthetic local observations, not sustained production capacity.
