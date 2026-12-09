-- One schema per layer of the architecture (see README / CLAUDE.md).
-- Tables themselves are created later by each layer's own DDL (sql/<layer>/).

CREATE SCHEMA IF NOT EXISTS stg;        -- staging: noisy extracts of the simulated source systems
CREATE SCHEMA IF NOT EXISTS truth;      -- ground truth of the generator. NEVER read by the pipeline.
CREATE SCHEMA IF NOT EXISTS ext;        -- external mocks: RSR, Graydon, FRISS daily file
CREATE SCHEMA IF NOT EXISTS raw_vault;  -- Data Vault 2.0 hubs / links / satellites (simulates Snowflake)
CREATE SCHEMA IF NOT EXISTS biz_vault;  -- business vault: current-state views, PIT, bridge
CREATE SCHEMA IF NOT EXISTS er;         -- entity resolution output
CREATE SCHEMA IF NOT EXISTS scoring;    -- scenario hits, scores, reason codes, analyst feedback
CREATE SCHEMA IF NOT EXISTS ops;        -- job runs, run_id, operational metadata

COMMENT ON SCHEMA truth IS 'Generator ground truth. Readable by the admin (back-test) only, never by the pipeline role.';
