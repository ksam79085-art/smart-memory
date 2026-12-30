# Smart Brain 2.1 Secure • 1.4.0 candidate

Offline development package. No deployment, account edits, model runtime or remote data changes. Based on the available memory-only workspace snapshot. Keep the plugin folder separate from the backend. Package version is local. The existing connector reference in plugin/.app.json is unchanged. Never point a development test at production.

## Offline verification
Use Python 3.12 with backend/public_requirements.txt and httpx installed. Run from backend with python -m unittest -v. Temporary local SQLite databases and ephemeral signing keys are used. See tests.txt. Test warnings concern Starlette and Pydantic settings. The missing brain_query test is intentional. Docker and live accounts were not tested. No real credentials included.

## Feature map
1. Context recovery — project_resume rebuilds context on request from saved checkpoints.
2. Persistence — encrypted per-subject SQLite, explicit writes, previous fact/rule format supported.
3. Memory verification — memory_check returns keyed evidence or unknown.
4. Conflicts — same normalized key with a different value blocks insertion. Use a stable key, including when updating legacy records.
5. Universal memory — portable selected handoff and optional read-only OAuth clients. No automatic account linking.
6. Mistakes — save the failure and required fix, surface recent lessons during resume.
7. Projects — one ns per project, project record and typed list.
8. Decisions — required rationale, source and version trail.
9. Assumptions — separate type and unconfirmed verdict.
10. Expiry — hidden from routine reads, explicit historical review remains possible. Expiry does not erase data.
11. Isolation — OAuth subject plus namespace. Spaces organize a single account, not independent team ACLs.
12. Goals — progress, deadline and completion.
13. Tasks — open, blocked, overdue and done. On-demand only, no background notifications.
14. Recall — synonyms, spelling similarity, aliases and host-supplied query expansion. No embedding model.
15. Reality check — compare claims with stored values and surface contradictions in the host. No external truth guarantee.
16. Evidence — user-supplied source, record ID and timestamp in milliseconds. Source is not independently authenticated.
17. Vault — extra OAuth scope on vault_ namespaces. Same encrypted database. No separate password or zero-knowledge guarantee.
18. Time machine — restore a previous revision by appending a new version. Expired revisions require explicit renewal via update.
19. Forget — transactionally remove version chain, incident links and searchable rows. Resume is generated on demand. No verification of manual copies, chat logs, external backups or physical disk erasure.
20. Graph — link people, documents and other records by ID. One-hop incoming and outgoing edges resolve to active versions.

## Example MCP calls in an isolated test project
- memory_remember {"ns":"horizon","type":"decision","text":"Keep memory only","details":{"key":"architecture","reason":"Avoid inference costs","source":"Design review"}}
- memory_remember {"ns":"horizon","type":"checkpoint","text":"Tests passed","details":{"next_step":"Review documentation"}}
- project_resume {"ns":"horizon"}
- memory_check {"ns":"horizon","key":"architecture","claim":"Enable local inference"}

## Before any future rollout
Compare the snapshot against the then-current repository. Test in staging with synthetic accounts first. Keep the original issuer, master key and volume for compatibility. Preflight existing spaces named vault_ (case insensitive) because these become restricted. Do not use the old runtime for vault data. The public entrypoint is public_server only.
Vault defaults off. To test in staging, configure scope memory:vault in the provider, provision only approved users, enable SMEM_ENABLE_VAULT=true and request the scope explicitly with a dedicated consent flow. Never grant it as a general default. Verify granted scopes in staging.
Optional additional clients need separate OAuth registration, same issuer, audience and subject mapping. SMEM_APPROVED_READ_CLIENTS and SMEM_SHARED_NAMESPACES take comma-separated allowlists, both empty by default. These settings are server-wide. Use only dedicated opt-in spaces in isolated deployments. All allowed readers can read the authorized subject's listed spaces including history. Leave disabled for multi-tenant use pending per-user grants. No Gemini or Claude connector has been registered.
Existing capacity, rate limits and database limits remain. Search scans decrypted namespace records in process. Stress-test before increasing limits. Dates in details are Unix seconds. Metadata is encrypted in the existing source field. Identifiers, namespace, type, status and timestamps remain visible in SQLite. Use non-sensitive names. The server enforces scopes, the assistant handles consent and interpretation.
