# Smart Brain 2.1 Secure — MCP Registry preparation

Version: backend 1.9.0. Package brand: Smart Brain 2.1 Secure.

This directory contains metadata prepared for the official [MCP Registry](https://modelcontextprotocol.io/registry/about). It is **not an active Registry listing**. This public source code and metadata are not the same as an OpenAI Plugins Directory publication.

The hosted server offers 26 memory/workflow tools over streamable HTTP. Authentication is mandatory; it verifies the token issuer, audience, approved OAuth client identity and user subject. It does not run a local or external language model. Host model reasoning is separate.

## Before publishing metadata

- Confirm an external test account can sign up and authenticate through an independently configured approved OAuth client; verify separate account storage and scopes. The existing private ChatGPT integration is tested, but generic MCP clients have not been approved or verified. Never publish a client secret or disable token checks. Do not present this endpoint as anonymously available or as a universal one-click installation.
- Verify Railway capacity/budget and provider terms before inviting users. The default refill rates are 12 calls/minute per subject and 120/minute globally; bursts are bounded. No unlimited usage.
- Confirm the beta listing satisfies the Registry's public-availability requirements, then authenticate the maintainer with the GitHub personal namespace `io.github.ksam79085-art`. Refer to the [official publisher authentication documentation](https://modelcontextprotocol.io/registry/authentication).
- In the directory with `server.json`, use the official verified publisher CLI and its supported publish command. Verify the resulting Registry listing via its read API. Do not publish until the above gate passes.

## Self-hosted developer evaluation

Clone the [public source](https://github.com/ksam79085-art/smart-memory) and follow its [deployment documentation](https://github.com/ksam79085-art/smart-memory/blob/main/DEPLOYMENT.md). Supply your own valid OAuth configuration and encryption secret and keep storage separate. Do not use the maintainer's keys, database or configuration. Source distribution is for developer self-host/testing; it is not a free unlimited hosted service.

[About](../ABOUT.md) • [Privacy](../PRIVACY.md) • [Terms](../TERMS.md) • [Support](../SUPPORT.md)
