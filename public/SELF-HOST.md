# Smart Brain 2.1 Secure — self-host beta 1.9.0-beta.1

This is **manual source installation for developers**, not a hosted enrollment service, a one-click MCP client install, or an approved ChatGPT directory listing. The public source tag contains the memory-only 26-tool MCP server. It has no bundled model, inference route or external inference API dependency. Your MCP host assistant handles reasoning.

## 1. Obtain and evaluate the pinned source

```sh
git clone --depth 1 --branch v1.9.0-beta.1 https://github.com/ksam79085-art/smart-memory.git
cd smart-memory
python -m venv .venv
. .venv/bin/activate
python -m pip install -r public_requirements.txt
python -m unittest discover -v
node --test edge/test.mjs
```

Alternatively, run the disposable synthetic container. It creates test credentials and records internally and serves a synthetic health endpoint only; this is not a hosted authenticated service.

```sh
docker build -f Dockerfile.staging -t smart-memory:synthetic-staging .
docker run --rm --network none --memory 500000000 --memory-swap 500000000 --cpus 1 smart-memory:synthetic-staging
```

## 2. Configure your own independent test server

Use a Docker-capable host, a separately controlled HTTPS endpoint that ends exactly in `/mcp`, and your own OAuth 2.1 identity provider/client. This setup may require independent hosting, DNS, identity-provider and client approval. Do not use the developer's hosted endpoint or credentials, and do not assume public OAuth signup is available.

The server verifies an RS256 JWT using the HTTPS issuer's JWKS. Configure your issuer to issue access tokens whose **audience** matches your complete canonical resource URL, whose **azp** is your authorized client ID, whose **sub** is a real distinct user, and whose scope includes `memory:read`. Grant `memory:write` and `memory:delete` only where intended. Client-credentials tokens are rejected. This release accepts ChatGPT/Platform OpenAI origins in its HTTP transport security settings; generic browser clients are not automatically supported. Validate your particular client integration first; do not disable the authentication or origin checks.

Create a private environment file locally (replace placeholders with your own values, keep it outside the checkout, and never upload it). Generate a fresh 32-byte random key; it must remain unchanged for this specific test volume.

```sh
umask 077
cat > "$HOME/smart-memory-beta.env" <<'EOF'
SMEM_PUBLIC_RESOURCE=https://YOUR-OWN-HTTPS-HOST/mcp
SMEM_OAUTH_ISSUER=https://YOUR-OWN-OAUTH-ISSUER/
SMEM_OAUTH_CLIENT_ID=YOUR-OWN-APPROVED-CLIENT-ID
SMEM_STORAGE_MODE=local
PORT=8080
EOF
printf 'SMEM_PUBLIC_MASTER_KEY=%s\n' "$(openssl rand -hex 32)" >> "$HOME/smart-memory-beta.env"
chmod 600 "$HOME/smart-memory-beta.env"
docker build -f Dockerfile.public -t smart-memory:1.9.0-beta.1 .
docker volume create smart-memory-beta-test
docker run --rm --name smart-memory-beta \
  --env-file "$HOME/smart-memory-beta.env" \
  --mount source=smart-memory-beta-test,target=/data \
  --publish 127.0.0.1:8080:8080 \
  smart-memory:1.9.0-beta.1
```

Use a separately configured HTTPS reverse proxy to route your canonical resource host to the loopback listener, preserve its original `Host` header, and pass OAuth bearer authorization; the MCP server itself does not implement the identity provider or provision TLS. Configure only your own approved MCP client. Confirm `/health`, OAuth protected-resource metadata, verified user-token access, distinct test-user storage, read/write/delete consent and rejection of unauthorized requests. Never mount any existing production data volume for this evaluation.

Storage persists in the dedicated `/data` volume. Preserve its encryption key privately; loss of the key can prevent recovery. Start with synthetic data, not secrets or real personal data. Default rate limits permit a subject burst of 40 calls at a 12/minute refill and 120 aggregate calls/minute with a 120-call global burst; these are bounded and configurable. Capacity and costs depend on your deployment and provider terms.

See [deployment/rollback notes](https://github.com/ksam79085-art/smart-memory/blob/v1.9.0-beta.1/DEPLOYMENT.md) and the [public source beta release](https://github.com/ksam79085-art/smart-memory/releases/tag/v1.9.0-beta.1). [Privacy](PRIVACY.md) • [Terms](TERMS.md) • [Support](SUPPORT.md).
