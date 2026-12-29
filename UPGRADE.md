# Smart Memory 5.3.0 — reviewed backend upgrade

Based on the public `ksam79085-art/smart-memory` main tree
`24c3c3f0623af25728cee69f3e4f040ebb6015f2`. All original tracked files are
included. The patch has not been pushed: the linked GitHub account had read
permission only. No production memory, server, token or remote deployment was
modified.

## Changes

- `access.py`: credential-derived owner/editor/viewer roles, exact namespace
  checks, hashed token grants, default-deny on HTTP/remote MCP. The existing
  single configured owner token remains supported. A client-provided role is
  never trusted. Legacy HTTP and dashboard routes use the same secured handler.
- `hybrid_router.py`: direct Ollama loopback, optional configured OpenAI or
  Gemini endpoints, task complexity selection, privacy-aware fallback, a
  30-second soft total deadline, up to four model attempts (two per provider),
  cooldown and response validation. Public cloud requests must be explicitly
  permitted by owner configuration, the authenticated principal and the
  request. Retrieved memories are never sent to cloud routing. No external
  embeddings or automatic background memory mutations run in HTTP mode.
- `server.py`: REST `POST /v1/chat` and MCP `brain_query`; all six existing
  remote MCP memory tools retained. Authenticated read/write paths and each
  batch action check permissions before engine calls. Health is redacted for
  anonymous clients. Namespace list is filtered. Model and memory errors
  return safe messages; no blind write replay.
- `_engine.py` and `memory_engine_v5.py`: fix wrong-namespace delete removing
  another namespace's search index; rollback failed mutations and fallback to
  same-namespace scan when FTS fails.
- Packaging explicitly maps the existing root files to the smem package.
  Existing SQLite schema and key format are unchanged.

## Before applying

1. Back up your existing SQLite database, encryption key file and private
   deployment configuration using a secure local backup. Do not commit any.
2. Apply the patch on a new branch from your current repository after checking
   that the base has not changed. The archive also contains a complete updated
   source tree for manual review. Do not replace a newer branch blindly.
3. Run the tests in an isolated environment. Test with a copy of your database
   and existing key, not live personal memories.
4. Configure auth before exposing HTTP or MCP. Anonymous mode is intentionally
   no longer supported, even if SMEM_AUTH_REQUIRED=false. Existing clients
   need a valid bearer token (or X-API-Key). Do not expose plaintext HTTP to
   the internet; use your trusted TLS-terminating deployment/tunnel. Review
   allowed origins and deployment egress.
5. Reconnect/refresh the ChatGPT MCP app tool list after secure deployment, so
   that brain_query appears. It is not currently installed on the live plugin.

## Local build and tests

Python 3.9+ supported by the original project; tests executed in Python 3.12.
Use an isolated virtual environment; install the project's secure encryption
dependency (cryptography) if not present; the original crypto format is retained.

    python -m unittest discover -s tests -v
    python -m pip install --no-build-isolation .
    smem token

Use that generated high-entropy token through your private server secret
configuration as SMEM_AUTH_TOKEN. Do not paste it in chats or commit it. For
scoped collaborators, create a private config file outside the repository and
set SMEM_RBAC_FILE to its absolute path. It accepts:

    {
      "principals": [
        {
          "subject": "project-reader",
          "role": "viewer",
          "namespaces": ["project"],
          "token_sha256": "REPLACE_WITH_SHA256_HEX_OF_A_UNIQUE_RANDOM_TOKEN",
          "cloud_allowed": false
        }
      ]
    }

Each principal uses an independent random token. Compute its SHA-256 digest
locally, for example with Python getpass and hashlib; do not reuse exposed
tokens. Owner may have ["*"] or an exact namespace list; editor can read,
save and update but cannot delete; viewer is read-only. Rotate a token by
editing private config and restarting the server. The legacy token is an
owner across namespaces; omit it if only scoped grants are desired. RBAC
applies to HTTP/MCP connector, not direct local Python/stdio or old standalone
CLI programs; protect shell and OS-level file access separately. Production
multi-user deployments should provide stronger identity/lifecycle management
and centralized audit logs.

For the local model, install and run Ollama on the backend's own host and
configure OLLAMA_URL (loopback only) plus OLLAMA_MODEL. No model is downloaded
or installed by the patch. Choose a model matching available RAM.

For optional cloud fallback, set SMEM_ALLOW_CLOUD=true on the server, set the
approved provider's private API key and valid model environment variables.
OpenAI/Gemini credentials are not included. Cloud requests can incur charges;
no paid service is enabled by default. Public cloud calls receive only the
request prompt, not retrieved memory, and require the caller's explicit
allow_cloud=true and privacy=public. Private queries use local only.

Run with an authenticated config:
    smem serve --host 127.0.0.1 --port 8765

Example (request body only; add verified Authorization bearer header):
    POST /v1/chat
    {"message":"Design a public project outline","ns":"default","privacy":"public","allow_cloud":true}

The model result includes reply, provider, route and attempts. A missing model
or exhausted recovery returns a failure rather than claiming an answer was
generated. Do not send private facts or credentials in a public query.

## Verification and limitations

Development tests used actual temporary encrypted SQLite databases and an
HTTP server with synthetic records, mock model callbacks, and a real loopback
mock Ollama API. No existing data was accessed. No real cloud credentials,
real Ollama model inference, production TLS/authenticated ChatGPT MCP session,
load testing, or multi-process deployment were verified. Recovery catches
transport/validation failures and SQLite contention; it cannot guarantee
factual truth. This is a local integration candidate, not a production
security audit. Model health and role config are in-process; full distributed
revocation, rate limiting and durable tamper-evident audit are deployment work.
