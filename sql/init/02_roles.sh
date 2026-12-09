#!/usr/bin/env bash
# Creates the two runtime roles. Shell (not .sql) because passwords come from env vars.
#
#   datagen  : writes stg / truth / ext (synthetic generator + its loader)
#   pipeline : reads stg / ext, writes raw_vault -> scoring, ops, and the AGE graph.
#              Has NO privilege at all on schema `truth`: the rule "scenarios never
#              read the ground truth" is enforced by the database, not by discipline.
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v pipeline_user="$PIPELINE_USER" -v pipeline_pwd="$PIPELINE_PASSWORD" \
     -v datagen_user="$DATAGEN_USER"   -v datagen_pwd="$DATAGEN_PASSWORD" \
     -v db="$POSTGRES_DB" <<'EOSQL'
CREATE ROLE :"datagen_user"  LOGIN PASSWORD :'datagen_pwd';
CREATE ROLE :"pipeline_user" LOGIN PASSWORD :'pipeline_pwd';

GRANT CONNECT ON DATABASE :"db" TO :"datagen_user", :"pipeline_user";

-- datagen: owns the tables it creates in stg / truth / ext
GRANT USAGE, CREATE ON SCHEMA stg, truth, ext TO :"datagen_user";

-- pipeline: read-only on stg / ext (incl. tables datagen will create later)
GRANT USAGE ON SCHEMA stg, ext TO :"pipeline_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"datagen_user" IN SCHEMA stg, ext
    GRANT SELECT ON TABLES TO :"pipeline_user";

-- pipeline: full control on its own layers
GRANT USAGE, CREATE ON SCHEMA raw_vault, biz_vault, er, scoring, ops TO :"pipeline_user";

-- pipeline: AGE. create_graph() creates a schema (needs CREATE on the database)
-- and registers it in ag_catalog.
GRANT CREATE ON DATABASE :"db" TO :"pipeline_user";
GRANT USAGE ON SCHEMA ag_catalog TO :"pipeline_user";
-- read the graph catalog (graph_exists() checks, label introspection)
GRANT SELECT ON ag_catalog.ag_graph, ag_catalog.ag_label TO :"pipeline_user";

-- Explicitly nothing on truth for pipeline. Revoke PUBLIC defaults for good measure.
REVOKE ALL ON SCHEMA truth FROM PUBLIC;
EOSQL
