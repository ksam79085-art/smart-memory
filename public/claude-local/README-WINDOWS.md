# Smart Brain 2.1 Secure — Claude Desktop local beta (Windows)

**Free private local memory**, not the hosted Claude connector or shared ChatGPT memory. Requires a Windows PC and the Claude Desktop app (not Android/iPhone, browser, or claude.ai). Claude itself still needs its own account and normal usage allowances; the memory server charges no API/hosting fees. The local data stays in the PC's private user folder but content returned to Claude is sent to Claude for chat reasoning. Use only synthetic data initially.

Source: [v1.9.0-beta.1](https://github.com/ksam79085-art/smart-memory/tree/v1.9.0-beta.1), commit d1428b7eebcb8e75356a9934e6166a932cb9dde2. The ZIP contains the tagged memory service source and separately tested local launcher, config helper and smoke test. No production keys, data, URL settings, or model files are included.

## Install on Windows

1. Install [Claude Desktop](https://claude.com/download) and sign in; install [Python 3.12](https://www.python.org/downloads/). Fully quit Claude Desktop before editing its configuration.
2. Extract the entire ZIP to a folder in your Windows user profile, then open PowerShell in the extracted folder (containing this README and `source`). Run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\source\public_requirements.txt
.\.venv\Scripts\python.exe .\test_claude_local.py (Resolve-Path .\source).Path
```

The smoke test creates and deletes disposable synthetic data. It must print two PASS lines. If it fails, stop and report the actual error.

3. Run this only after the test passes:

```powershell
.\.venv\Scripts\python.exe .\configure_claude_desktop.py --source (Resolve-Path .\source).Path --data (Join-Path $env:LOCALAPPDATA "SmartBrainClaudeLocal") --config (Join-Path $env:APPDATA "Claude\claude_desktop_config.json")
```

This adds one `smart-brain-local` entry, preserves previous configuration, and backs up existing JSON to `claude_desktop_config.json.smart-brain-backup`. It refuses to overwrite a different existing Smart Brain entry or malformed JSON. Keep the extraction folder at the same location. The local database folder is created on first use; do not put it on a network drive or shared/public account.

4. Fully restart Claude Desktop, including quitting it from the notification tray if it is still running. In a new chat enable the Smart Brain local tools. Ask: “Using actual Smart Brain tools, list the memories in namespace claude-demo. Do not read other namespaces or save anything.” Expect an empty fresh list. Approve a separate synthetic write and retrieval to test the connector.

5. If Claude does not display the tools, Settings → Developer → Edit Config is the official manual config route. Compare the entry with `claude-config.example.json` (replace placeholders, merge only this entry; never overwrite the complete existing JSON). On Windows logs are in Claude's logs folder under LOCALAPPDATA or APPDATA. Do not share logs containing private data.

## Security and limitations

- The connector uses only private parent-process stdin/stdout and a single local OS account as its trust boundary. There is no HTTP server or network OAuth access; it cannot be installed into Claude web/mobile. Never expose or proxy this script publicly.
- Dedicated data folder, random generated key and encrypted SQLite database. Keep both local and restricted to your Windows user account; use Windows device encryption and check the folder security ACL. Do not copy in existing or production memory. Avoid running more than one local MCP process against this folder.
- All 26 names listed with no brain_query. Save/search/list, namespace isolation, encrypted storage marker, restart persistence and preview/delete verified through actual MCP SDK child process on Linux/Python 3.12 using exact tagged dependencies. Windows GUI and Windows-specific execution still need user verification. No live Claude sign-in or hosted deployment is claimed.
- No external inference from the memory engine; provider settings are cleared, outbound inference helper fails closed. Claude itself is the assistant and uses its account quota.
- To uninstall the connector, remove only `smart-brain-local` from the Claude Desktop JSON, leaving all other entries intact, and restart Claude. The data folder remains; delete it only if you intentionally want to remove your local test memories and key.

Official references: [Claude Desktop local MCP](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop), [MCP local-server configuration](https://modelcontextprotocol.io/docs/develop/connect-local-servers).
