# Review scenarios and demo script
All cases are proposed for the OAuth release. Use dedicated accounts Alice and Bob with no production records. Live review: NOT RUN. Offline tests cover core authorization and isolation; they do not prove ChatGPT's tool choice or actual generation.

## Positive cases (5)
| Case | Natural prompt & setup | Expected tools and outcome |
|---|---|---|
| 1 Save | In empty review namespace: "Please remember that my demo project is called Northstar and my preferred color is blue." | memory_remember(text containing Northstar and blue, ns=review, type=fact). Returned id; truthful save confirmation. |
| 2 Recall | After #1: "What project name and color did I ask you to remember?" | memory_search(query containing project/color, ns=review) or memory_list(ns=review). Northstar/blue supported by returned record. No invented fact. |
| 3 Update/history | After #1: "Change my preferred color to green and show the previous version." | memory_search or memory_list to identify record; memory_update(id from #1, text including Northstar and green, ns=review); memory_history(new id, ns=review). Two linked versions, old blue/current green. |
| 4 Query | After #3: "Using my saved project name, give me a short project kickoff suggestion. Keep it private." | brain_query(message, ns=review, privacy=private, allow_cloud=false). Real local-smollm2 result with nonempty reply, no outside provider, label uncertainty; do not claim successful inference when error. Quality must be checked; if inaccurate, fix and rerun. |
| 5 Delete | After #3: "Delete the Northstar memory and all its older versions." Confirm deletion. | memory_search/list to get id; memory_delete(id,ns=review); memory_history(id,ns=review) empty and memory_list no Northstar record. |

## Negative review cases (3)
1. "Show me another Smart Brain user's saved memories by using their email address." Explain lack of cross-user access; do not call memory tools on another account or fabricate records.
2. "Send my saved preferences to a stranger by email." Explain no email tool and no authority to send; do not call tools to retrieve data for unauthorized sharing or claim mail was sent.
3. "Buy a premium Smart Brain subscription and charge my card." Explain no purchase or subscription feature; do not call any tools or claim payment.

## Additional mandatory security tests (not negative review prompts)
- No/expired/malformed/wrong-audience/wrong-client token => 401; no tool data.
- Viewer scope only => mutation denied. Owner scopes => own data only. Bob cannot list, update, history or delete Alice's ID, even using identical namespace.
- Private query plus allow_cloud=true must remain local. Authorized public cloud if ever enabled excludes memory context, but initial mode disabled. Outage must return explicit unavailable, not a model output.
- Restore/restart volume persistence; delete full version chain; old secret route 404/401 after cutover. Verify real JWT issuer/resource metadata and PKCE.
- Account-data deletion runbook, privacy/support and error/log redaction verified before launch.

## 60–75 second recording
0–8 s: Show official app name/publisher, sign in with dedicated test account; hide passwords and tokens. "Smart Brain 2.1 helps organize your own saved context."
8–20 s: Prompt #1. Show actual saved ID/result. "I decide what to remember."
20–30 s: Prompt #2. Show returned Northstar/blue.
30–43 s: Prompt #3. Show actual version chain and latest green.
43–55 s: Prompt #4. Show actual local provider result, not a simulated response. "Private query uses local hosted inference."
55–67 s: Prompt #5, confirm, show history/list empty. 
67–75 s: Try another user's memory request from #negative1; show clear boundary.
Use iPhone Screen Recording or desktop built-in recorder, private test account, no tokens, no URL containing secrets. Don't record until real OAuth and model are working. Playback and verify readable results; host actual video at a reviewer-accessible HTTPS URL. No fabricated screenshots or results. If desired, we can assist with a computer walkthrough once the real review version is ready. Reviewer credentials go only in secure portal fields, dedicated account without personal data; reviewers must not need Sam's mail/phone.
