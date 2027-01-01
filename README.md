# Smart Brain Secure

Smart Brain provides encrypted, per-user memory over an authenticated MCP endpoint. The public MCP entrypoint provides exactly 26 memory and workflow tools. It has no independent inference tool, local model process, model artifacts, paid model API, or cloud inference dependency. The host assistant reasons with user-authorized memory.

## Try the public onboarding demo

The [browser-local demo](https://ksam79085-art.github.io/smart-memory/) uses fictional data and sends no MCP requests. See the [connection guide](docs/index.html#connect), [self-host installer](SELF-HOST.md), and [feedback / beta access](https://github.com/ksam79085-art/smart-memory/issues/9). Live access requires an approved authenticated connector. Public demo publication is independent of Railway.

## Shared MCP memory

MCP-compatible clients can use the same memory service when they authenticate as the same user subject. OAuth issuer, audience, scopes, and client identity are verified; each subject maps to its own encrypted SQLite database. Additional trusted OAuth client IDs can be explicitly listed in `SMEM_OAUTH_CLIENT_IDS`; this change is separate from the existing primary-client configuration and must be reviewed before deployment. `SMEM_APPROVED_READ_CLIENTS` remains read-only and requires explicitly shared namespaces.

This is shared access to one MCP memory source, not a provider-native background synchronization API. Clients must call the MCP tools. Chat content is not automatically read or copied; `memory_handoff`, `chat_preview`, and `chat_import` retain their selection and consent steps. No unsupported Claude, ChatGPT, or other provider memory API is claimed.

## Memory-only public deployment

`Dockerfile.public` is the default Railway image. Existing OAuth and encrypted per-subject SQLite storage remain unchanged. The optional shared origin and synthetic staging Dockerfiles are also memory-only; no model download or inference CI job is involved. Historical library/CLI compatibility code is not mounted as a public API.

Default subject admission allows a burst of 40 tool calls, replenishing at 12/minute; service-wide admission allows 120 in a burst, replenishing at 120/minute. Both are configurable and bounded, not unlimited. See [RATE-PERFORMANCE.md](RATE-PERFORMANCE.md). Shared mode is opt-in and requires separate migration evidence and a matching canonical endpoint; it is not production deployment.

## Verification

The test suite uses temporary databases and generated test signing keys; it does not touch production memory. Run:

```sh
python -m unittest discover -v
```

See [DEPLOYMENT.md](DEPLOYMENT.md) for isolated Railway staging, configuration, verification gates, and rollback steps. No production deployment or merge is performed by this branch.
