-- Apply once to a NEW isolated PostgreSQL database as its owner.
-- No public Data API tables; the runtime role cannot create/alter/drop schema.
BEGIN;
CREATE ROLE smem_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
CREATE SCHEMA smem_shared;
REVOKE ALL ON SCHEMA smem_shared FROM PUBLIC;
GRANT USAGE ON SCHEMA smem_shared TO smem_runtime;
CREATE TABLE smem_shared.control (
    singleton boolean PRIMARY KEY CHECK (singleton),
    binding text NOT NULL CHECK (binding ~ '^[a-f0-9]{64}$'),
    global_tokens double precision NOT NULL CHECK (global_tokens BETWEEN 0 AND 120),
    rate_at double precision NOT NULL,
    snapshot_count integer NOT NULL DEFAULT 0 CHECK (snapshot_count BETWEEN 0 AND 100),
    total_bytes bigint NOT NULL DEFAULT 0 CHECK (total_bytes BETWEEN 0 AND 134217728)
);
CREATE TABLE smem_shared.snapshots (
    identifier text PRIMARY KEY CHECK (identifier ~ '^[a-f0-9]{64}$'),
    version bigint NOT NULL CHECK (version > 0),
    ciphertext bytea NOT NULL CHECK (octet_length(ciphertext) BETWEEN 29 AND 4194332)
);
CREATE TABLE smem_shared.subject_rate (
    identifier text PRIMARY KEY CHECK (identifier ~ '^[a-f0-9]{64}$'),
    tokens double precision NOT NULL CHECK (tokens BETWEEN 0 AND 40),
    rate_at double precision NOT NULL
);
ALTER TABLE smem_shared.control ENABLE ROW LEVEL SECURITY;
ALTER TABLE smem_shared.snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE smem_shared.subject_rate ENABLE ROW LEVEL SECURITY;
CREATE POLICY runtime_control ON smem_shared.control TO smem_runtime USING (true) WITH CHECK (true);
CREATE POLICY runtime_snapshots ON smem_shared.snapshots TO smem_runtime USING (true) WITH CHECK (true);
CREATE POLICY runtime_rates ON smem_shared.subject_rate TO smem_runtime USING (true) WITH CHECK (true);
REVOKE ALL ON ALL TABLES IN SCHEMA smem_shared FROM PUBLIC;
GRANT SELECT ON smem_shared.control TO smem_runtime;
GRANT UPDATE(global_tokens,rate_at,snapshot_count,total_bytes) ON smem_shared.control TO smem_runtime;
GRANT SELECT,INSERT,UPDATE ON smem_shared.snapshots TO smem_runtime;
GRANT SELECT,INSERT,UPDATE,DELETE ON smem_shared.subject_rate TO smem_runtime;
COMMIT;
-- Admin must create a dedicated login and GRANT smem_runtime TO that login,
-- with inheritance enabled. Never expose this schema in Supabase Data API.
-- Do not grant the service postgres/owner or service_role credentials.
