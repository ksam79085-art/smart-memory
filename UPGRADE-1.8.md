# Smart Brain 2.1 Secure — 1.8.0

The existing 26 MCP tools keep their names and OAuth scopes. No database migration, new credentials, external model, provider connection or background job is needed.

## Workflows

- Open a space with project_resume. The result contains a focus action, checkpoint, open and blocked items, deadlines, task progress, recent activity, possible conflicts and an inventory. Supported hosts can render a read-only HTML resource with five tabs. Other hosts can use the structured response. Local filtering covers the 30 most recent active entries. Use memory_search for full-space recall. The timeline tab shows 20 recent change events, with old and expired values withheld.
- Use memory_history for an explicitly requested record or omit id for an explicitly requested space. Optional kind, since and until filters use an inclusive lower and exclusive upper time bound in Unix seconds. Results show UTC time, change type and changed fields. Page with offset, limit (1 to 50, default 20) and expected_snapshot. Permanently removed chains have no history here.
- The review step of project_run and project_resume flag possible contradictions among current facts, assumptions, decisions and rules. New saves and updates return signals involving that record. Existing key conflicts still block replacement. Signals compare simple assignments, aliases and some negations. They may miss a difference or flag equivalent statements. Check context before choosing a correction.
- Use memory_handoff on up to eight selected active records. Redaction defaults to true. Inspect portable_json before manually copying to another assistant. No account linking, automatic sharing, permission transfer or external network access occurs. To import a compatible excerpt, select reviewed chat_preview indices and explicitly approve chat_import with preview_id. Imports remain untrusted documents and never overwrite original memory types. Split long excerpts as needed.
- Privacy scans can mask a name repeated within the same text, chat excerpt or selected handoff. Some introductory English and Hinglish phrases are recognized. Standalone names may still pass through. Minimize input and check output before sharing.
- Empty read-only spaces now use a true in-memory database. The persistent encrypted store, volume, default capacity, worker and request limits are unchanged.

## Verification

Run python -m unittest discover from the project root with the public requirements and the HTTP test client installed. The suite uses temporary stores, test identities and locally signed tokens. Verify that project_resume advertises the dashboard resource, and that the live tool result contains dashboard. A host may need a tool metadata refresh to expose the widget and optional history arguments.
