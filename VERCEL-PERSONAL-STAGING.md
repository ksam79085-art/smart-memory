# Vercel personal staging only — no live deployment performed

Vercel [Hobby pricing](https://vercel.com/pricing) is intended for personal,
non-commercial use. This branch is only for a private personal synthetic
evaluation, not the public Smart Brain release or business production.
Do not activate a Pro trial, paid project, marketplace billing, add-ons,
AI Gateway or any third-party service requiring payment.

[Hobby limits](https://vercel.com/docs/plans/hobby): 1,000,000 monthly function
invocations, 4 CPU-hours, 360 GB-hours provisioned memory, 100 GB data transfer,
10 GB fast origin transfer. Hobby pauses or limits features when allowances
expire, without overage purchase. These are not sustainable capacity numbers.
[Native Python runtime](https://vercel.com/docs/functions/runtimes/python)
supports ASGI + async lifespan and a single function; [limits](https://vercel.com/docs/functions/limitations)
include 2 GB/1 vCPU, 300s maximum, 4.5 MB request/response (except streamed
responses), 500 MB standard Python bundle and 1024 shared file descriptors.
We choose maxDuration 60s and one IAD region near the test DB. No persistent
filesystem, background daemon, model or local memory DB. No quota bypass.

## Implementation

vercel_app:app exports a FastAPI/ASGI app, starts the existing 26-tool MCP
app within ASGI lifespan, preserves signed OAuth checks, stateless HTTP,
and distributed encrypted PostgreSQL snapshots. Missing/conflicting config
fails closed. Responses use no-store. It does not access the test database
at import/build. The isolated Supabase schema still needs secure initialization.

## Isolated configuration and verification gates

1. Confirm that the exact Vercel personal Hobby team has free quota, no paid
   add-ons/trial, and personal/non-commercial purpose. Import only this branch
   into a dedicated test project. Leave Railway and Render unchanged.
2. Keep existing isolated Supabase project free and smem_shared schema private.
   Generate test-only master key and UUID in protected secret storage, create
   dedicated least-privilege SQL login and initialize binding; see
   SUPABASE-SHARED-PROTOTYPE.md. No production data or credentials.
3. Use [Supabase transaction pooler](https://supabase.com/docs/guides/database/connecting-to-postgres)
   for serverless (IPv4, verified Connect panel host, port 6543). Custom role
   username includes project ref. Existing psycopg adapter disables prepared
   statements, uses short transactions and closes every connection. No
   owner/service_role credentials. Live compatibility still requires a test.
4. Download provider CA from verified Supabase dashboard
   ([TLS docs](https://supabase.com/docs/guides/platform/ssl-enforcement)).
   Put PEM text in SMEM_PG_CA_PEM. Set SMEM_PG_DSN (dedicated role connection
   string with transaction pooler host/port and sslmode=verify-full) as
   Vercel Secret. App writes only public CA to private temp path.
5. Configure isolated values and Secrets:
   - SMEM_VERCEL_TEST_ONLY=true
   - SMEM_STORAGE_MODE=postgres-v1
   - SMEM_MIGRATION_VERIFIED=true only after verified isolated init/recovery.
   - SMEM_PUBLIC_MASTER_KEY (Secret; test-only 64 hex digits)
   - SMEM_PG_STORE_ID (stable test UUID)
   - SMEM_OAUTH_ISSUER (approved dedicated test issuer)
   - SMEM_OAUTH_CLIENT_ID (approved dedicated test app)
   - SMEM_PUBLIC_RESOURCE (exact stable https://<personal-name>.vercel.app/mcp
     and isolated OAuth API audience; preview URLs are not equivalent).
   - No process-rate overrides, admin DSN, local DB or production secrets.
   See [Vercel Secret handling](https://vercel.com/docs/environment-variables/sensitive-environment-variables).
6. Keep deployment and OAuth restrictions aligned: exact stable URL, issuer and
   audience, only dedicated test app and approved account(s), no actual user
   memory. Vercel login/protection interstitial is not proof of MCP connectivity.
   Do not add paid password protection or share a protection bypass credential.
7. Run real HTTPS, TLS, Auth0, signed MCP and bounded load tests with synthetic
   material. CI uses disposable real Postgres, signed test JWTs and generated CA,
   not the real network path, provider credentials or a Vercel deployment.
   Before public or commercial usage, obtain explicit approval and hosting
   plan permitted for that usage.

The isolated Supabase test DB's 500 MB database cap and 5 GB egress, current
application 100-account and 128 MiB payload caps, and 120/min shared global
rate budget remain. Adding Vercel does not increase these quotas. Same
verified issuer+subject, shared store ID, master key and DB are required.
No stale local fallback. No production cutover or 300,000-user capacity claim.
