-- =============================================================================
-- Business vault: "current state" views, one per raw satellite: <sat>_current.
--
-- The raw vault keeps every version; most consumers (entity resolution, graph loading,
-- Streamlit) want the latest one. A view (not a table) is never stale and costs nothing to
-- maintain. Generated for every raw_vault.sat_* table: the first column is the parent key.
--
-- Note: delta extracts cannot tell us that a record was DELETED in the source, so
-- "current" = last version received. Production would need full extracts or CDC with
-- a status-tracking satellite for that (see docs/data_vault.md, limits).
-- =============================================================================
DO $$
DECLARE
    r       record;
    parent  text;
BEGIN
    FOR r IN
        SELECT table_name FROM information_schema.tables
        WHERE table_schema = 'raw_vault' AND table_name LIKE 'sat\_%' AND table_type = 'BASE TABLE'
    LOOP
        SELECT column_name INTO parent FROM information_schema.columns
        WHERE table_schema = 'raw_vault' AND table_name = r.table_name AND ordinal_position = 1;
        EXECUTE format(
            'CREATE OR REPLACE VIEW biz_vault.%I AS '
            'SELECT DISTINCT ON (%I) * FROM raw_vault.%I ORDER BY %I, load_dts DESC',
            r.table_name || '_current', parent, r.table_name, parent);
    END LOOP;
END
$$;
