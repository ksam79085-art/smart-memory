# Public listing and legal/support website drafts
Status: draft for the proposed OAuth-only release. Do not publish before verifying actual deployment, support contact and retention practices. Sam Khan is the intended developer identity, subject to platform verification. These are draft terms, not legal advice; review jurisdiction-specific obligations before global release.

## Listing
**Name:** Smart Brain 2.1
**Developer:** Sam Khan
**Category:** Productivity
**Short description:** Secure AI memory assistant
**Full description:**
Smart Brain 2.1 helps you organize useful facts, preferences and notes across your authenticated sessions. Explicitly save information, search or list personal memories, correct an entry while retaining its version history, and delete records and their versions. An optional local-model query can use saved context only when verified model artifacts are configured; otherwise it reports unavailable without fabricating a response. Each account has its own memory storage, and external model routing is disabled. The service is designed for personal organization, project context and everyday learning. AI outputs may be incomplete or inaccurate, and service capacity is limited. Smart Brain 2.1 is an independently developed plugin by Sam Khan, not a product or endorsement of OpenAI.
**Availability:** All supported countries, subject to local requirements and service availability.
**Commerce:** None; no paid purchases or subscriptions in this release.

## Website / About
# Smart Brain 2.1
Your personal, searchable memory for ChatGPT and supported plugin hosts.
Developed by Sam Khan.

Store useful facts and preferences you choose to save, find them later, revise outdated information, inspect previous versions, and delete your records. Where a deployment has verified local model artifacts, Smart Brain can use stored context for local model-assisted answers; otherwise the query tool is unavailable. Sign in to access your own memory; saved memory is separate from other accounts. The initial release is free to use within available capacity and does not offer paid upgrades. It is not a replacement for the host's own memory settings, a secure password manager, or a professional advisor.

Learn more: [Privacy Policy URL] | [Terms of Service URL] | [Support URL].
No affiliation or endorsement by OpenAI is implied.

## Privacy Policy
# Smart Brain 2.1 Privacy Policy
Effective date: [date of release]
Operator: Sam Khan, independent developer.
Contact for privacy or verified deletion requests: [private contact/request channel].
Public bug reports: [verified support page URL].

### Information handled
When you sign in, our identity provider handles sign-in information and provides an authenticated account identifier, token permissions, and technical details needed to authorize requests. Smart Brain processes the text, namespace, search query, record identifiers and other arguments sent to its tools. When you ask to save a fact or rule, the service stores the record, related metadata, and linked versions when updated. If a verified local model is configured, it processes model queries to generate replies; otherwise inference is unavailable. Do not submit passwords, access keys, payment details, sensitive personal information or information you do not have permission to share. The plugin is not intended as a vault for such data.

### Purposes
We use information to verify identity, keep each account's records separate, perform requested memory operations, generate model responses when local inference is configured, limit abuse, troubleshoot failures and maintain security. We do not sell personal data or operate advertising or paid subscriptions through this initial plugin release. We do not automatically save every message; only requested tool actions persist memory. The plugin does not read all ChatGPT conversations or replace ChatGPT's separate memory or privacy controls.

### Storage and processors
The service stores memory on a persistent Railway volume using separate per-account SQLite files and encrypted memory text. Technical metadata and some derived search/index metadata may remain outside the encrypted record text. Railway hosts the backend; the configured OAuth identity provider handles authentication. The host platform separately processes the conversation and tool results according to its own terms and privacy practices. These providers may process data in different jurisdictions. When configured, local inference runs on the hosted server, not on your device; the current default image has no model artifacts and does not perform inference. External AI routing is disabled, and saved memory is not sent to an outside model API. Any future external inference would require a policy update, explicit permission and applicable controls. No method of storage or transmission is perfectly secure.

### Retention and deletion
Saved memories and their version history remain until you delete them or request deletion of your account's stored memory, subject to legal obligations and service closure. A memory deletion removes the requested record and its linked versions from the active database. Deletion from the live database does not necessarily mean immediate physical erasure from the underlying storage device or service-provider backups. [Confirm actual backup/snapshot and provider log retention, deletion schedule, and whether temporary technical logs exist before publication.] Queries are processed for responses and are not automatically persisted as memory. The host platform and identity provider may have independent retention policies. You can list and search your saved memories, correct them through the update tool, see version history, delete individual records and their history, and request full account-data deletion using the private contact above. We will verify your ownership before acting. Do not post account identifiers, private memory, tokens or deletion evidence in public issues.

### Security and user choices
We use HTTPS, authenticated access, scope-based permissions, encrypted memory text, account-specific storage, and access limitations intended to prevent unauthorized access. You can revoke the plugin's authorization in your host or identity provider settings; revocation does not by itself delete saved memories. No security measure guarantees complete protection. Report suspected vulnerabilities through the private channel.

### Children, rights and changes
The plugin is not directed to children under 13. Use must comply with the applicable platform's age requirements and laws. Depending on your jurisdiction, you may have rights of access, correction, deletion, restriction, objection, portability or complaints to a supervisory authority. Use the private contact for such requests. We may revise this policy to reflect future changes; the current version and effective date will be posted on this page. We will provide any notice or obtain consent required by applicable law. For questions, use the listed privacy contact.

## Terms of Service
# Smart Brain 2.1 Terms of Service
Effective date: [release date]
Operator: Sam Khan.
Support: [verified support page URL].
Privacy requests: [private contact/request channel].

### Service
Smart Brain 2.1 is a personal memory and optional local model-assistance plugin. It supports user-authorized storage, retrieval, revision, history, deletion and, where a verified local model is configured, inference. Your use is subject to applicable law and the host platform's terms. By using the service, you agree to these terms to the extent permitted by applicable law. The service is not affiliated with or endorsed by OpenAI.

### Eligibility and access
Use the service only if you meet the host's age requirements and applicable law. Keep your sign-in credentials secure. You are responsible for using an account you are authorized to access. Do not attempt to access another user's data, bypass authentication, interfere with service operation, scrape or overload the service, upload malware, infringe rights or misuse the plugin. We may restrict access when reasonably necessary for security, abuse prevention, legal obligations or service limits.

### Your content and control
You retain your rights in submitted content. You authorize us to process it as needed to perform your requested operations and provide the service under our Privacy Policy. Save only information you are entitled to provide. Do not use this service as a password vault, medical record system, legal archive, or sole backup of important data. You can review, edit and delete saved memories using supported tools. The Privacy Policy describes account-data deletion and provider retention.

### AI limitations and availability
AI-generated responses may be wrong, incomplete or outdated. Verify important results independently. The service does not provide professional medical, legal, financial or other regulated advice. The initial release has no paid products, purchases or subscriptions. Resource limits, maintenance, outages or provider limitations may interrupt service; availability, response speed and accuracy are not guaranteed. We may change or discontinue functionality with notice where required.

### Responsibility and disputes
To the extent permitted by applicable law, the service is provided as available without guarantees of continuous operation or error-free results. Nothing in these terms excludes, restricts or waives rights, remedies or liabilities that cannot lawfully be excluded, including mandatory consumer protections. Contact us first for service concerns; applicable law and competent courts or other available dispute resolution remain governed by your legally applicable rights. No specific court or governing-law clause is assumed in this draft.

### Changes and contact
We may update these terms and will publish the current version and effective date, providing legally required notice. Stop using the service if you do not agree to revised terms. Contact the published support channel for help and the private channel for privacy/security matters.

## Support page
# Smart Brain 2.1 Support
Developer: Sam Khan.
Get help with sign-in, memory, search, updates, deletion or model availability.

**Normal help / bug report:** [verified public GitHub Issues URL]
Use a new issue with a short description, steps to reproduce, approximate time, expected behavior, actual behavior and a sanitized screenshot if helpful. Do not include OAuth tokens, private memory, emails, secret URLs, databases, passwords or API keys. Public issues can be read by anyone.

**Privacy, full account deletion, or security concerns:** [private contact/request channel]
Use this private channel, not GitHub Issues. We will provide identity verification instructions when required. Never send a password or a bearer token.

Frequently asked questions:
* Why did a query fail? Local inference is available only when the deployment has verified model artifacts configured. If enabled, the model may be warming up, unavailable, at capacity or recovering. We do not fabricate a successful inference.
* Can I correct my memory? Ask to update a record. Earlier versions remain linked until the record is deleted.
* Can I delete a memory? Ask to delete the specific memory and its versions. Use the private request channel for full account-data deletion.
* Is it free? The initial version has no paid purchases or subscription; resource limits apply.
* Is my memory visible to other users? Normal authenticated operations are scoped to your own account; report any suspected isolation issue privately.

Maintained by Sam Khan. No guarantee of support response time is asserted.
