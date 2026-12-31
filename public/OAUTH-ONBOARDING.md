# OAuth onboarding — current hosted endpoint and manual beta gate

**Status:** hosted enrollment for new external clients is not yet verified. The source/self-host beta is available, and the existing approved private ChatGPT client is separate. A public server URL is not an authorization credential and is not by itself a one-click connector.

## Observed public metadata (December 31, 2026)

- MCP resource: `https://smart-memory-production.up.railway.app/mcp`.
- Protected-resource discovery advertises that identical resource, an HTTPS Auth0 issuer, bearer header authentication, and `memory:read`, `memory:write`, `memory:delete`.
- Unauthenticated `tools/list` returned HTTP 401 with a Bearer challenge and the resource metadata URI; no tools or records were returned.
- Both Auth0 discovery documents advertise authorization-code exchange and PKCE S256. The authorization-server discovery advertises issuer identification.
- Neither document advertises a dynamic-registration endpoint (DCR) or client ID metadata document registration (CIMD). These metadata observations do not establish the tenant's private admin settings or whether end-user signup is enabled.
- The source verifies RS256 issuer, audience, expiration, subject and scope and enforces the `azp` OAuth client allowlist. Newly created clients are not automatically trusted. Client-credentials tokens are rejected. No public beta client ID, approved callback, public signup test or independent Claude/Codex sign-in currently has verified evidence.

Run the credential-free check:

```sh
python public/check_oauth_metadata.py
```

It performs only public metadata requests and an unauthenticated challenge; PASS does not imply successful enrollment.

## Safe manually enrolled beta (administrator preparation, not live configuration)

Use separate isolated staging OAuth issuer/resource, test users, encryption key and storage. Verify the actual free plan allowance before creating resources. On the current production service, do not change OAuth settings, data, volume, key or endpoint without a separately reviewed cutover. Do not enable open dynamic registration merely to make URL-only onboarding work: Auth0 documents that open DCR can let anyone create a client. A client-specific allowlist is intentional here.

1. In an authorized Auth0 dashboard, create a **dedicated, named** client per supported external host (not a reuse of the existing private ChatGPT client). For a public native client, use authorization code + PKCE S256 and token-authentication method `none`; never embed a client secret. For a confidential hosted client, keep its secret only in the supported protected client configuration. Disable unnecessary grant types; ensure user signup/connection and API grants are appropriate for the beta. These settings have not been inspected or changed by this release.
2. Register only that client's exact allowed redirect URI(s), not a wildcard. Use the exact staging API audience/resource and scoped user-delegated access. Verify by a real token exchange that the access token—not ID token—contains the expected issuer, audience, scope and authorized client `azp`. Do not infer that Auth0 honors the MCP `resource` parameter merely because OAuth discovery works.
3. Configure the staging server's `SMEM_OAUTH_CLIENT_IDS` to explicitly trust the newly verified client when full user-authorized access is intended. If read-only is intended, use `SMEM_APPROVED_READ_CLIENTS` with an explicit `SMEM_SHARED_NAMESPACES` restriction. Do **not** remove the issuer/audience/client/subject checks or accept anonymous, API-key or machine tokens instead. Keep all keys and actual secrets private.
4. Verify that a first-time synthetic user can sign up/login and authorize, then list the 26 tools. Using a separately authenticated synthetic identity, prove the first account's memory is inaccessible. Test read-only denial and cross-client access only when the same verified user subject is used. Confirm consent for writes and deletion previews, then clean up synthetic data. No production data may be copied to this staging test.
5. Check the actual free service/identity allowance and application limits. Auth0's published Free plan has 25,000 monthly active users and its support documentation describes a 10-application/SSO limit per free tenant; these do not establish the account's current remaining capacity. Do not enable paid features or promise unlimited use.

### Claude custom connector

Claude's official [custom connector instructions](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) support an administrator-provided OAuth client. Only after the dedicated beta client exists and is approved:

- Add the exact beta MCP URL; choose OAuth and **Your own OAuth client**.
- Use the registered client ID and, only if that client is confidential and the host permits it, supply its secret via the protected connector UI.
- Auth0 must register the callback `https://claude.ai/api/mcp/auth_callback` exactly for that client. The normal PKCE consent and user login must complete.
- Do not choose no-sign-in or share a fixed bearer token. DCR/CIMD cannot be assumed from current production metadata.

This procedure is supported by Claude's documentation; it has not been authenticated end-to-end against Smart Brain.

### Codex external MCP configuration

Codex supports a pre-registered OAuth client in its configuration. On the actual supported version, consult the [configuration reference](https://developers.openai.com/ja-JP/docs/config-file/config-reference) and use the exact callback Codex requests, configuring a fixed loopback listener only where the registered redirect and Codex's callback agree. Do not guess a redirect or relax its validation. A staging example (placeholders, not a ready-to-use hosted configuration):

```toml
[mcp_servers.smart-brain-beta]
url = "https://YOUR-BETA-HOST/mcp"
oauth_resource = "https://YOUR-BETA-HOST/mcp"
scopes = ["memory:read", "memory:write", "memory:delete"]

[mcp_servers.smart-brain-beta.oauth]
client_id = "YOUR-REGISTERED-PUBLIC-CLIENT-ID"
```

After the exact callback and approved client are configured, use `codex mcp login smart-brain-beta`; the CLI's help confirms OAuth login and optional scopes. No secret belongs in the public config. End-to-end Codex login and this client's callback have not been verified against the current hosted endpoint.

### Sources

- [OpenAI MCP authentication](https://developers.openai.com/plugins/build/auth), including exact redirect and resource/audience requirements.
- [Auth0 public vs. confidential applications](https://auth0.com/docs/get-started/applications/confidential-and-public-applications).
- [Auth0 Dynamic Client Registration](https://auth0.com/docs/get-started/applications/dynamic-client-registration).
- [Auth0 third-party API application grants](https://auth0.com/docs/get-started/applications/third-party-applications/configure-third-party-applications).
- [Auth0 free plan](https://auth0.com/faq) and [application limit guidance](https://support.auth0.com/center/s/article/create-application-button-is-disabled-in-auth0-free-plan).

This is a documented manual-beta preparation path, not an authorized client registration, an authenticated public install, a deployment, or a marketplace/Registry approval.
