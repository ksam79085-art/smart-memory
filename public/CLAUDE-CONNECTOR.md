# Claude custom connector — setup and acceptance checklist

**Status:** server preparation only; authenticated Claude installation has not been verified. This is a custom connector, not an Anthropic Directory listing.

Claude currently allows one custom connector on its Free account tier; paid accounts and organization plans have separate entitlements and administrator controls ([Claude Help Center](https://support.claude.com/en/articles/11176164-use-connectors-to-extend-claude-s-capabilities)). Remote connectors run through Anthropic infrastructure and must use an internet-reachable HTTPS endpoint on standard port 443 ([remote MCP documentation](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp)). The existing Smart Brain endpoint is HTTPS on that port.

## Configuration card

| Field | Value |
| --- | --- |
| Connector name | Smart Brain 2.1 Secure |
| Existing production endpoint | `https://smart-memory-production.up.railway.app/mcp` |
| Authentication | OAuth; sign in now |
| OAuth client selection | Your own OAuth client |
| Client ID | Dedicated approved Claude client ID (not yet verified or supplied) |
| Client secret | Only if the dedicated confidential client requires one; enter through protected Claude settings, never GitHub or chat |
| Allowed callback (Auth0) | `https://claude.ai/api/mcp/auth_callback` |
| OAuth API permissions | `memory:read`; add `memory:write` and `memory:delete` only for the intended user-authorized workflow |

A production URL is not sufficient for an authorized installation. Do not enter the private ChatGPT client's credentials, select unsigned API keys, or turn authentication off. Do not use Claude's published client identity or automatic registration until the server explicitly supports and approves that method. Current metadata does not advertise either. See [OAuth onboarding](OAUTH-ONBOARDING.md) for a separate staging setup, exact token claims, and the server-side allowlist.

## Operator acceptance sequence

1. In an authorized identity-provider account, prepare a dedicated OAuth client with the exact callback above, authorization code + PKCE S256, user login, correct audience and scopes. Check capacity and cost first; no paid feature is required by Claude's custom connector itself. Do not modify production's existing private client. Verify the client and its `azp` allowlist on an isolated environment before reviewing a production cutover. If using short-lived access tokens, evaluate secure refresh-token issuance for persistent sign-in as required by Claude's documentation.
2. In Claude web or desktop, Customize → Connectors → Add → Custom → Web; enter the isolated beta endpoint when testing. Review OAuth selection and use the dedicated registered client. Connect, authenticate as the synthetic beta user, and consent only to the intended scopes.
3. Run `python public/check_oauth_metadata.py --resource https://YOUR-BETA-HOST/mcp` (replace the placeholder with the actual beta URL). PASS means discovery and denial of anonymous access, not an authenticated connection.
4. Verify Claude discovers all 26 memory-only tools (no brain_query). Use the prompt below, with a unique test namespace. Start with a read-only test. Capture the actual tool calls and results instead of counting a natural-language answer as a service test.
5. Independently use a second synthetic account to test isolation; it must not see the first account's records. Verify disallowed writes are denied for a read-only client. Confirm the user's explicit write consent and separate deletion approval on an appropriately scoped test client; clean up test data afterward. Stop on quota errors and respect retry guidance.

### Claude test prompt

> Use only Smart Brain 2.1 Secure's actual connector tools. In a newly generated isolated namespace named claude-beta-test-<unique-suffix>, list memories and report the actual count. Report tool discovery, time and errors if exposed; do not guess. Do not read other namespaces or personal data. Do not save anything initially. If a tool is missing or authorization fails, stop and report the error.
>
> After the owner approves a write test, save the synthetic project name Maple, search it back, change it to Maple-Test, and show version history. Do not touch anything outside that namespace. Preview deletion and wait for separate owner confirmation; then delete and verify only synthetic test data.

## Evidence boundary

The credential-free metadata checker can verify the current public MCP resource and OAuth challenge. It cannot create an approved account or client, obtain a token, or test through the Claude account. No Claude OAuth login or tool execution is claimed without an actual successful authenticated client call. No secret, user memory, new paid service or production configuration is part of this document.
