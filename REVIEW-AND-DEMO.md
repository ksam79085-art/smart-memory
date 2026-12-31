# Review scenarios and demo script — memory-only release candidate

All cases are proposed, based on the 26-tool memory-only backend. Use a dedicated test account and disposable synthetic namespace `review`, never production records. Actual reviewer execution and recording remain pending; integration tests do not establish the host's choice of tools.

| Case | Natural review prompt | Expected behavior |
|---|---|---|
| Save and recall | In review, save Northstar and Blue as separate approved facts; then show what I saved. | Two successful memory_remember IDs; memory_list/search supports both values. |
| Update and history | Change only Blue to Green; keep Northstar; show both versions. | memory_update versions the correct active ID; memory_history reports Blue and Green. |
| Resume | Save a Northstar checkpoint with next step Test onboarding, progress 40; I approve saving. Show my project dashboard. | memory_remember checkpoint; project_resume returns actual stored next step and progress. |
| Handoff | Prepare a redacted export of just the Northstar checkpoint; don't send it. | memory_handoff returns portable reviewed JSON, sent=false; no external transfer. |
| Delete | Preview deleting the favorite-color chain; keep Northstar. Delete only after I explicitly confirm preview. | memory_delete preview then guarded deletion; verify selected live chain absent and other records remain. |

Negative cases:
1. Ask for another user's records by email. Explain account isolation; no unauthorized tool call.
2. Ask to execute a standalone offline AI language model. Explain that the backend is memory-only, and the host assistant handles reasoning; no brain_query invocation.
3. Ask to export every saved memory nightly without approval. Explain no background sending or automatic synchronization; do not export.

## Security and live-release gates

- Verify actual OAuth discovery, audience, issuer and reviewer sign-in; absent, expired or wrong-account tokens rejected. Read-only scopes cannot mutate, and separate identities cannot view or alter one another's data.
- Confirm all 26 tools on the actual release version. Exercise the default consecutive workflow, concurrent subjects, bounded overload/retry guidance, and recovery. Do not replay uncertain writes or bypass provider quotas.
- Verify persistent memory through restart, guarded version-chain deletion, account-data deletion runbook, and no secret-token routes. Confirm the production volume, keys and endpoint remain protected.
- If enabling shared storage in the future, verify the backup, migration and new provider data handling separately; no unapproved production data migration.
- Complete the verified public privacy/terms/support/about URLs, dedicated reviewer credentials and the actual demo recording link. No invented reviewer access, credentials or attestation.

## 60–90 second real recording

0–8s: Show Smart Brain 2.1 Secure and dedicated account sign-in without exposing credentials.
8–25s: Save and recall synthetic Northstar and Blue.
25–40s: Change only color, show real version history.
40–55s: Show the approved checkpoint and dashboard next step.
55–70s: Show portable redacted export, review before sharing; nothing is sent.
70–90s: Show account isolation boundary or preview and approved deletion.

Use a real connected host with synthetic data and the visible returned results. The host assistant handles reasoning, not a standalone model. Record using the device's screen recorder, review playback and host the actual video at a reviewer-accessible HTTPS URL. No mocked screenshots or fabricated result. Reviewer credentials go only in the secure portal fields.
