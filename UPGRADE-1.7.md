# Smart Brain 2.1 Secure backend 1.7.0

This update preserves the 26 tool names and input schemas, the OAuth scopes, encryption keys, SQLite format and MCP URL. No model or new network service is added.

## Runtime

- The search path skips superseded rows and filters by type before decryption. History and restore still load the version chain.
- For 16 or more candidate rows, a per-process cache stores the best ten IDs, ranking information and total count. It keeps at most 128 queries. It stores no plaintext queries or record text. Query keys are keyed hashes scoped to a user, namespace, filters and a fingerprint of the active database rows. Every lookup still checks authorization, reads the current snapshot and decrypts the selected records.
- Cache entries cannot be reused after 60 seconds or the earliest upcoming expiry in the candidate set. Writes invalidate cached entries for that account. A cache miss still scans and decrypts the active rows. First queries over large datasets remain a scaling limit.
- Database work uses a bounded worker pool controlled by `SMEM_TOOL_WORKERS` (1 through 64, default 2). A per-account lock serializes edits to a single user's database. Reads for a new user use temporary storage, so browsing an empty account does not consume a durable slot. New database admission is serialized. Keep a single server process on one persistent volume. Neither admission nor the request limits are distributed.
- `SMEM_MAX_USERS` controls persistent databases (1 through 10000, default 50). Existing users keep access even if this cap is reduced. At least 32 MiB of free space is required for a new file. Budget for up to 1024 SQLite pages per database plus journal and filesystem space before raising the cap. The free space check does not reserve future storage. `SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE` defaults to 12 (range 1–1000); `SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE` defaults to 120 per process (range 1–60000). These defaults are operational safeguards, not measured capacity. Neither is shared across replicas.
- Answer review supports integer powers via ^ and ** with right associativity, exponent magnitude up to 64, a conservative size check before raising a power and a 2048-bit limit on intermediate numerators and denominators. Ambiguous 0^0 and unsupported powers are listed as unchecked. A negative power of zero is undefined.

## Reproduce locally

Run from the repository root with Python 3.12, public requirements and the Starlette test client dependencies installed. All measurements use temporary storage.

```sh
python -m unittest discover -p 'test*.py'
python bench_search.py
python bench_accounts.py
```

The search benchmark uses a local signing key and an in-process MCP test client. The four different search terms each match every synthetic record. Seven repeats follow for the last term. Ten users with 100 records each run six simultaneous batches after warming their caches. The separate account test writes and reads one record in each of 1000 isolated stores with a test-only limit of 1000. It does not simulate 1000 simultaneous users.

## Local measurements

Three runs per version on the same development host, ordered 1.6, 1.7, 1.7, 1.6, 1.6, 1.7. Use the same benchmark script against both checkouts. Each value is a mean in milliseconds. The tests exclude external network and ChatGPT response generation. Short runs are noisy.

| Scenario | Calls per version | 1.6.0 | 1.7.0 |
| --- | ---: | ---: | ---: |
| Repeated query, 1 record | 21 | 10.53 | 10.95 |
| New queries, 100 records | 12 | 21.51 | 23.41 |
| Repeated query, 100 records | 21 | 20.23 | 12.54 |
| New queries, 500 records | 12 | 69.71 | 69.09 |
| Repeated query, 500 records | 21 | 65.43 | 19.40 |
| Ten concurrent users, repeated query | 180 | 187.66 | 116.30 |

The largest measured improvement was on repeated queries. New queries did not consistently improve. A production load test and volume budget check are still needed before raising capacity.
