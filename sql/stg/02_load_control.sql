-- =============================================================================
-- Load control (schema stg): one row describing the dataset currently in stg / ext.
-- Written by the datagen loader after each `make seed`.
--
-- Real feeds come with a control file (row counts, checksum, batch id). Here it lets the
-- Data Vault loader detect that `make seed` replaced the whole world (other seed / profile):
-- the raw vault is insert-only and must never mix two synthetic worlds.
-- =============================================================================
DROP TABLE IF EXISTS stg.load_control;
CREATE TABLE stg.load_control (
    dataset_sha256  text         NOT NULL,  -- same hash as manifest.json
    seed            integer      NOT NULL,
    n_claims        integer      NOT NULL,
    fraud_rate      numeric(5,4) NOT NULL,
    loaded_at       timestamptz  NOT NULL DEFAULT now()
);
