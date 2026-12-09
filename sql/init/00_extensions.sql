-- Runs once, at first container start (empty volume), as POSTGRES_USER.
-- AGE is preloaded by the server (shared_preload_libraries=age), so sessions
-- only need `SET search_path = ag_catalog, "$user", public` (see core/db.py).
CREATE EXTENSION IF NOT EXISTS age;
