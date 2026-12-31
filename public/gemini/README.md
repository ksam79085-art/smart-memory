# Gemini and Google Antigravity compatibility — Smart Brain 2.1 Secure

**Status:** this is a connector preparation and isolated backend interop test, not a verified signed-in Gemini/Antigravity installation or a Google Connected Apps Platform publication.

## Product choice as of December 31, 2026

- [Gemini Apps custom Connected Apps](https://support.google.com/gemini/answer/17209137) officially support linking a custom MCP HTTPS endpoint, but the current consumer feature is limited to adults in the US, personal Google Accounts, History enabled, and English. Direct custom apps are therefore not the supported personal-account route in India today. Do not misrepresent location or bypass eligibility. Eligible users connect through Gemini web first, then can use the linked app on mobile. [Developer Mode](https://developers.google.com/connected-apps/mcp/dev-mode/usage) can inspect actual tool calls for eligible accounts. Product-wide Google Connected Apps publication separately requires an [access application and review](https://developers.google.com/connected-apps/mcp/).
- Legacy Gemini CLI/Code Assist individual Google login stopped June 18, 2026 ([official deprecation notice](https://developers.google.com/gemini-code-assist/docs/deprecations/code-assist-individuals)). Do not rely on outdated install instructions or piggyback on the legacy OAuth token.
- [Google Antigravity](https://antigravity.google/pricing/) offers a personal Free plan within usage limits and [supports India](https://antigravity.google/docs/faq/). It supports remote Streamable HTTP MCP with OAuth. This is the supported Gemini-powered coding-agent alternative; it is a different product from Gemini Apps. Actual sign-in and plan eligibility must be checked on the user's account.
- [Gemini API](https://aistudio.google.com/docs/function-calling#mcp) supports Streamable HTTP remote tools in the Interactions API, with explicit headers and an allowed-tool list. That requires a separately authenticated Google developer API application and a valid user-delegated Smart Brain access token. [Free-tier access is restricted](https://aistudio.google.com/docs/pricing), and free-tier inputs may be used to improve Google products. No API request or billing change is part of this setup. Do not send personal stored memories as a test input.

## Antigravity custom MCP configuration

Use the [official MCP configuration](https://antigravity.google/docs/mcp/) and [OAuth integration details](https://antigravity.google/docs/build-mcp-servers/). The example [mcp_config.json](antigravity-mcp_config.example.json) intentionally contains placeholders for an independently configured beta server, not live credentials.

For an actual beta, use the self-host instructions in [SELF-HOST.md](../SELF-HOST.md) and [OAuth onboarding](../OAUTH-ONBOARDING.md). Current production resource is `https://smart-memory-production.up.railway.app/mcp`; its discovery metadata does not advertise DCR or CIMD. A valid dedicated OAuth client must first be approved by the Smart Brain operator. Do not insert any existing private ChatGPT or Claude client credentials.

1. Register a dedicated approved Google Antigravity OAuth client in the isolated issuer, with authorization code + PKCE S256, intended user scopes, and the exact canonical audience.
2. Register the exact callback for your actual host:
   - Local Antigravity App, CLI and IDE: `https://antigravity.google/oauth-callback`
   - Antigravity Remote Agents: `https://antigravity.google.com/oauth/callback`
   A confidential client secret, if required, must only be entered through supported protected local/private configuration. Never commit it to the repository.
3. On the isolated Smart Brain server, approve the actual client identifier through the existing client allowlist. Do not remove user/audience/issuer/scope/signature checks. Verify the issued access token's `azp`, `sub`, audience and scopes locally without printing it.
4. In Antigravity App open Plugins → Installed → MCP Servers → Add MCP Server → Custom, or add the example config privately in `~/.gemini/config/mcp_config.json` (workspace variant `.agents/mcp_config.json`). Use `serverUrl` for Streamable HTTP, not legacy SSE. Select Your own OAuth client and the registered client ID, authenticate normally, and leave tool execution permissions in Ask mode. CLI users can run `agy mcp list` and then `/mcp` in the official runtime to inspect the connected server and authenticate when needed. Remote Agents use their own registered OAuth callback; configure it in the official supported UI/workflow for that surface.
5. Confirm the server reports precisely 26 tools and no `brain_query`. Start with a read-only count in a new synthetic namespace; ask before actual save/update/delete. The host does its own inference, not Smart Brain.

The source currently allows only ChatGPT/Platform OpenAI browser origins. A server-to-server MCP client that does not send an Origin header can be compatible at the transport level; a request carrying a different Origin may be rejected. Do not weaken this check or assume what Google transmits. Verify actual client network behavior in isolated staging before considering any reviewed production change.

## Isolated acceptance checklist

- Use distinct synthetic approved OAuth client identities for Claude and Google, a shared synthetic user subject, and a different second synthetic subject.
- Check actual JSON-RPC initialization, `tools/list`, save/search/history, selective-delete preview and approved cleanup, cross-client shared subject and distinct-user isolation.
- Confirm unlisted OAuth clients, wrong audiences, machine credentials and read-only mutation attempts fail.
- Use real client telemetry before calling live account setup a PASS. A backend integration run with synthetic signed tokens is not a Google or Claude OAuth login.

Test prompt for the actual authorized host:

> Use only Smart Brain 2.1 Secure's tool namespace. List memories in a fresh isolated namespace named google-beta-test-<unique-suffix>. Do not save anything or access other namespaces. Report actual tool call results. Stop on errors. After separate approval, save the synthetic project Maple, search it, update its version, and verify the same synthetic signed-in subject can read it through the approved Claude connector. Preview deletion and wait for owner confirmation before cleanup.

No production secrets, live data, paid model APIs, provider account changes, or claims of a public Google app listing are involved in this preparation.
