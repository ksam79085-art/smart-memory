# Submission archive generator
This folder is NOT a portal upload ZIP: the proposed OAuth server is not yet live and the four public pages, actual demo recording, approved brand icon, and individual identity are not verified. Never upload the full release-kit ZIP. The generator produces an archive containing only:
```
plugin.json
mcp.json
assets/icon.png
```
No .app.json, personal app binding, secret URL, tokens, environment file, databases, code, or test credentials. The canonical endpoint must be live and verified first. The user's current active app should not be deleted or duplicated as a preparation step.

After verification, use this single-line command (replace the descriptive placeholders with actual public URLs and paths; no secret):
```sh
python build-submission.py --issuer "YOUR_ACTUAL_HTTPS_ISSUER" --client-id "PUBLIC_CLIENT_ID" --website "VERIFIED_WEBSITE_HTTPS_URL" --support "VERIFIED_SUPPORT_HTTPS_URL" --privacy "VERIFIED_PRIVACY_HTTPS_URL" --terms "VERIFIED_TERMS_HTTPS_URL" --demo "VERIFIED_DEMO_HTTPS_URL" --icon "assets/icon.png" --verified
```
The checker validates structure and syntax only, not website content or OAuth liveness. Verify links and reviewer access manually. It sets targeting to all supported countries; choose no commerce and complete the verified personal identity Sam Khan in the portal. If your provider's token endpoint authentication differs, adjust the manifest to match it. The client secret goes in the portal's secure connection field, never here.
A generated candidate icon is included as assets/icon.png. Approve it before generating the final ZIP. Design: bold abstract brain silhouette formed by connected nodes and a small shield-shaped negative-space center, rich purple/blue on dark obsidian, no text, simple enough to recognize at 48 pixels. Use only the approved square PNG 256+ pixels.
