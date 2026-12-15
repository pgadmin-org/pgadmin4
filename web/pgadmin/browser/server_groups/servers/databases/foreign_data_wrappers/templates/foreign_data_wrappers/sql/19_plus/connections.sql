{# ============= Get the connection functions of foreign data wrapper ============= #}
SELECT nspname, proname as fdwconn,
       pg_catalog.quote_ident(nspname)||'.'||pg_catalog.quote_ident(proname) AS schema_prefix_fdw_conn
FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace nsp ON nsp.oid=pronamespace
WHERE pronargs=3 AND proargtypes[0]=26 AND proargtypes[1]=26 AND proargtypes[2]=2281
    AND prorettype=25;
