# Smart Brain Secure

Smart Brain provides encrypted, per-user memory over an authenticated MCP endpoint. The public MCP entrypoint preserves its 26 memory and workflow tools and adds a local-only `brain_query` tool. It fails closed unless an optional checksum-verified llama.cpp runtime and model are installed.

## Shared MCP memory

MCP-compatible clients can use the same memory service when they authenticate as the same user subject. OAuth issuer, audience, scopes, and client identity are verified; each subject maps to its own encrypted SQLite database. Additional trusted OAuth client IDs can be explicitly listed in `SMEM_OAUTH_CLIENT_IDS`; this change is separate from the existing primary-client configuration and must be reviewed before deployment. `SMEM_APPROVED_READ_CLIENTS` remains read-only and requires explicitly shared namespaces.

This is shared access to one MCP memory source, not a provider-native background synchronization API. Clients must call the MCP tools. Chat content is not automatically read or copied; `memory_handoff`, `chat_preview`, and `chat_import` retain their selection and consent steps. No unsupported Claude, ChatGPT, or other provider memory API is claimed.

## Local AI status

Paid/cloud inference remains disabled. `Dockerfile.public` includes the fail-closed inference integration but does not ship llama.cpp or model weights. `Dockerfile.local-model` defines an optional artifact image and refuses to build unless the model, llama-server, pinned source revisions, and SHA-256 values are supplied and validated. No verified model artifact/checksum or llama.cpp binary is currently available in this checkout, so no inference success, model license verification, or performance claim is made. Do not treat adapter/mock tests as inference results.

## Verification

The test suite uses temporary databases and generated test signing keys; it does not touch production memory. Run:

```sh
python -m unittest discover -v
```

See [DEPLOYMENT.md](DEPLOYMENT.md) for isolated Railway staging, configuration, verification gates, and rollback steps. No production deployment or merge is performed by this branch.
