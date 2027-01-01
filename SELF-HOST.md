# Self-host Smart Brain Secure in a separate installation

This installer copies the current 1.9.0 memory-only server, leaves the checkout and existing Railway production deployment unchanged, and creates a dedicated Python environment and encrypted per-subject data store. It builds no model, enables no cloud AI and needs no API key.

## Before starting

- Use Python 3.12 on Linux, macOS or Windows WSL. Package installation needs network access unless the exact pinned packages are already installed.
- Set up **your own** OAuth provider with HTTPS issuer, RS256 JWKS, authorization code + PKCE, and a resource identifier equal to your own public HTTPS MCP URL. Grant only the necessary scopes (`memory:read`, `memory:write`, `memory:delete`); enforce signup and role policy there. The backend also validates issuer, audience, expiry, subject, client (azp), and scopes.
- Register callback URLs exactly as supplied by each host. Use a separate approved OAuth client per host as needed. Keep any client secrets in the respective private connector configuration. The resource server itself does not need these secrets.
- Additional approved clients passed to the installer have full scope-dependent access, so only include clients you explicitly trust. No automatic client registration or shared storage is enabled.

Download/extract the complete repository branch archive, then from that directory:

```sh
python3 scripts/setup_selfhost.py --directory "$HOME/.smart-brain-local" \
  --issuer "https://YOUR-AUTHORIZATION-HOST/" \
  --resource "https://YOUR-MCP-HOST/mcp" \
  --client-id "YOUR_REGISTERED_CLIENT_ID"
```

Use your actual non-secret values. The installer refuses any pre-existing directory and paths inside the checkout or /data. All generated config and data are private to the installing user. It prints a start command like:

```sh
"$HOME/.smart-brain-local/.venv/bin/python" -I "$HOME/.smart-brain-local/run.py"
curl --fail http://127.0.0.1:8080/health
```

It listens **only** at 127.0.0.1. For a real remote connection, configure your own trusted TLS reverse proxy to forward the canonical hostname to that listener. Preserve the original Host header and Authorization header, and pass the MCP request/response headers; terminate TLS with a valid certificate. Never expose the raw listener or disable authorization. Public hosting, DNS, TLS certificates and OAuth provider plan limits depend on your setup; this installer does not provision or purchase anything.

Open the landing page's connection guide for the corresponding host. Use your own MCP URL rather than production's URL. Health returning 200 and unauthenticated /mcp returning 401 are expected. They do not prove OAuth login succeeds. Validate real access using your own approved account and an empty test namespace before storing anything important.

For an offline installation where **exactly** the four versions in public_requirements.txt are already installed in Python 3.12, add `--offline-system-packages`. This explicitly uses those local packages and checks their versions. Use the normal isolated environment for other installations.

## Backup and updates

Keep `private.json` (random encryption key) in a secure offline backup together with a consistent encrypted data backup; losing the key may make records unreadable. Never upload it or any data to GitHub. Do not re-run the installer on an existing directory. Review upgrades and backup/recovery before migrating. This PR is not a migration or deployment of production. Do not reuse production keys.

## If connection fails

Check exact resource and callback URLs, HTTPS and token endpoint auth method, approved client ID, scope and verified email. Separate OAuth subjects always get separate data, even if email addresses match. Never add unknown clients or relax verification.
