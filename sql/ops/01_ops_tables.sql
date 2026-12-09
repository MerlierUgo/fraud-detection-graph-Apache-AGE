-- =============================================================================
-- Operational metadata (schema ops), owned by the pipeline role.
-- Persistent: CREATE IF NOT EXISTS, never dropped by a job.
-- =============================================================================

-- One row per job execution. The run_id is also written in every JSON log line of the run,
-- so logs (stdout / Kubernetes) and this table can be joined (phase 6: UC4 / Airflow).
CREATE TABLE IF NOT EXISTS ops.job_runs (
    run_id       uuid         PRIMARY KEY,
    job_name     text         NOT NULL,
    started_at   timestamptz  NOT NULL DEFAULT now(),
    ended_at     timestamptz,
    status       text         NOT NULL DEFAULT 'running',  -- running | ok | warning | failed
    return_code  integer,                                  -- 0 ok | 1 blocking | 2 warning
    args         jsonb,
    metrics      jsonb,                                    -- rows inserted per table, ...
    error        text
);
CREATE INDEX IF NOT EXISTS job_runs_name_started ON ops.job_runs (job_name, started_at DESC);

-- Which synthetic world the raw vault was built from (stg.load_control.dataset_sha256).
-- The vault is insert-only: loading a different world on top would mix two realities.
CREATE TABLE IF NOT EXISTS ops.vault_source (
    dataset_sha256  text         PRIMARY KEY,
    seed            integer,
    n_claims        integer,
    first_run_id    uuid         NOT NULL,
    first_loaded_at timestamptz  NOT NULL DEFAULT now()
);

-- Batches (source table, extract date) already loaded into the raw vault: the watermark that
-- lets a monthly run load only the new extract. Written in the same transaction as the
-- batch itself, so a batch is either fully loaded and registered, or neither.
CREATE TABLE IF NOT EXISTS ops.vault_batches (
    source_table  text         NOT NULL,
    batch_date    date         NOT NULL,
    run_id        uuid         NOT NULL,
    loaded_at     timestamptz  NOT NULL DEFAULT now(),
    PRIMARY KEY (source_table, batch_date)
);
