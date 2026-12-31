# Smart Brain 2.1 Secure — 1.9.0 public beta

This is a public source/self-host evaluation release, not an approved ChatGPT marketplace app, hosted public enrollment, or a guarantee of compatibility with every MCP client. The Smart Brain server has 26 memory and workflow tools; the host assistant supplies reasoning. No independent language model or external model API is required for the public server.

## Try the source safely

Use Git and Python 3.12, plus Node.js 24 for the optional edge tests (the same major versions used by CI). Fetch the exact **v1.9.0-beta.1** release rather than a mutable development branch. Install the declared requirements into a disposable local virtual environment; installation needs package-download access, but the test accounts and memory databases are synthetic and local.

```sh
git clone --branch v1.9.0-beta.1 --depth 1 https://github.com/ksam79085-art/smart-memory.git
cd smart-memory
python -m venv .venv
. .venv/bin/activate
python -m pip install -r public_requirements.txt
python -m unittest discover -v
node --test edge/test.mjs
```

Alternatively download the [tagged source archive](https://github.com/ksam79085-art/smart-memory/archive/refs/tags/v1.9.0-beta.1.tar.gz), extract it, then run the same virtual-environment and test commands from the extracted repository directory. No GitHub account, Auth0/Railway account, real OAuth credentials, production MCP URL, or AI API key is needed for these tests.

For a short full-tool evaluation after dependency installation, run `python -m unittest -v test_mcp_surface`: this exercises all 26 advertised MCP tools through the authenticated local HTTP test client, including sequential same-subject calls and independent-subject concurrency. It generates disposable signing keys, uses synthetic records, and fails if the external AI HTTP adapter is invoked. These are local tests, not a hosted live-service or ChatGPT marketplace demonstration.

Alternatively build and exercise the isolated synthetic container (uses test accounts and ephemeral storage; it exposes only `/health`):

```sh
docker build -f Dockerfile.staging -t smart-memory:synthetic-staging .
docker run --rm --network none --memory 500000000 --memory-swap 500000000 --cpus 1 smart-memory:synthetic-staging
```

The synthetic container runs its checks, then serves `/health` and remains running; stop it with Ctrl-C after reviewing the results. No port is published by the command above.

See [deployment notes](../DEPLOYMENT.md) for self-hosting the memory-only MCP server with a separately configured OAuth issuer, audience/resource, client ID, appropriate scopes, master encryption key, and persistent data directory. Keep credentials private, use separate synthetic test identities, and never use an existing production volume or encryption key for a test installation. Cross-client access is limited to the verified subject and trusted OAuth clients; additional clients are not authorized by this release. No model, paid service, additional resource, or production deployment is created by the above tests.

The default subject rate limit allows a burst of 40 tool calls and replenishes 12 per minute; default service-wide allowance is 120 per minute with a 120 burst. Limits are bounded and configurable. Storage and capacity remain constrained; no unlimited or 300,000-user capacity guarantee is claimed.

The older `smem-brain` 5.3.0 packaging metadata names MIT, but this tagged beta has no standalone project LICENSE file. Clarify the current release's license with the maintainer before redistributing it; public visibility alone is not a blanket redistribution grant.

Project links: [About](ABOUT.md) · [Privacy](PRIVACY.md) · [Support](SUPPORT.md) · [Terms](TERMS.md). No affiliation or endorsement by OpenAI is implied.
