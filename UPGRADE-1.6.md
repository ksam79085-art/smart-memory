# Smart Brain 2.1 Secure · Backend 1.6.0

This candidate keeps the existing 26 MCP tool names, OAuth scopes, storage format, endpoint and plugin identity. No inference provider or new runtime dependency is required. A branch alone does not change a running service.

## Memory and projects

| Tool | What changed | How to use it |
|---|---|---|
| memory_remember | Alias cleanup and conflict details | Compare different_fields and existing_version before proposing a correction. |
| memory_search | Hindi and Hinglish terms, exact matches first, match explanations | Filter by kind and inspect matched_fields and match_methods. Coverage is a ranking signal. |
| memory_list | Pagination snapshot | Supply expected_snapshot from page one. Restart at zero if records changed. |
| memory_check | Recognizes previously saved claims | Distinguish matches_older_version from the current verdict. |
| memory_update | No-op detection, changed fields and reopening completed tasks | Use the active ID. An unchanged edit produces no new version. |
| memory_history | Per-version field changes and expiry flags | Review old values only when requested. |
| memory_graph | Up to three hops, distances and a 60-node cap | Set depth to 1–3. Edges reference root IDs. Check truncated. |
| memory_restore | Read the proposed differences before creating a new version | Set preview to true, then confirm the exact prior and active IDs. Expired versions cannot be restored as-is. |
| memory_delete | Preview and stale-ID protection | Set preview to true, confirm scope, then pass expected_current_id from the preview. Deletion is irreversible. |
| memory_handoff | Ordered, deduplicated selection with optional redaction | Prefer redacted=true. Review the preview. No automatic transfer. |
| project_resume | Task totals, blocked and overdue counts, ready task ID | A saved checkpoint takes priority. The fallback only selects open work. |
| project_run | Configurable reminders on demand and blocked tasks missing next steps | Set horizon_days from 0 to 365. No scheduled job is created. |
| preference_feedback | Temporary style preferences | Set expires in Unix seconds. Changing an existing preference requires its current ID. |

## Review and workflows

| Tool | What changed | How to use it |
|---|---|---|
| privacy_scan | Labelled names and introductions in English, Hindi and Hinglish, labelled addresses, PAN-like strings | Review every result before sharing. An unlabeled name may remain. Never submit credentials. |
| chat_preview | Redaction count, selectable indices and preview fingerprint | Review the minimized text and obtain explicit approval before import. |
| chat_import | Optional change detection and new vs duplicate counts | Pass preview_id with the approved indices. It checks the redacted preview, not identity or consent. |
| answer_review | Exact fractions, parentheses, operator precedence, Indian and international grouping | Use one equation per line with a numeric right side. Report unchecked_count separately. Up to 30 equations, 48 expression tokens each. |
| prompt_review | Structured template, missing-input questions and acceptance checks | One criterion per line. Supply facts for the placeholders. |
| review_evidence | Repeated references, incomplete observations and follow-ups | Check original sources independently. Labels alone cannot establish truth. |
| proof_of_work | Missing fields and list of unresolved requirements | Supply actual observations and artifact references. The tool compares values only. |
| compare_answers | Word-aware phrase checks, price ties and unknown prices | Provide distinct labels, one currency and explicit token counts. |
| what_if | Revenue, cost, contribution, margin and net change | First scenario is the baseline. Prices and costs are assumed constant. |
| document_check | Within-document duplicates, conflicting locations and matched keys | Provide extracted fields with locations. No unit conversions are assumed. |
| undo_preview | Already-restored detection and size delta | A changed snapshot blocks rollback. External writes are never performed by this tool. |
| undo_change | Preview for the current record's parent | Pass preview=true first. Verify the active ID before confirming. |
| performance_report | Backend version, tracking start time, per-tool status and p50/p95/max latency | Up to 100 handler events per account and client in this process. Reports exclude themselves and transport/auth failures. |

## Verification and release

Run in a Python 3.12 environment with the public requirements installed.

~~~sh
python -m unittest -v test_public_release test_plus test_workflows test_upgrade
~~~

The test server uses synthetic users, temporary encrypted storage and generated test credentials. The 72 tests exercise all 26 handlers. Live OAuth, remote network latency, hosting capacity and external writes are outside this test.

No database migration is needed. Before a separately approved rollout, preserve the existing data volume, issuer, master key and client settings. Test in staging with an isolated data volume. Verify backend_version in performance_report after rollout and refresh the existing connector's tools to pick up optional arguments. Older clients can omit the new arguments. Preview checks only apply when supplied.

Rollback uses the previous backend with the same storage settings. Rolling back code cannot recover deleted data.
