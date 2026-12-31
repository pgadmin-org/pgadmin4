SELECT t.oid,t.tgname AS name, t.xmin, t.tgenabled AS is_enable_trigger, t.*, relname, CASE WHEN relkind = 'r' THEN TRUE ELSE FALSE END AS parentistable,
    nspname, des.description, l.lanname, p.proname AS tfunction,
    COALESCE(pg_catalog.substring(pg_catalog.pg_get_triggerdef(t.oid, true), 'WHEN (.*) EXECUTE (PROCEDURE|FUNCTION)'),
    pg_catalog.substring(pg_catalog.pg_get_triggerdef(t.oid, true), 'WHEN (.*)  \$trigger')) AS whenclause,
    -- We need to convert tgargs column bytea datatype to array datatype. Each
    -- argument ends with a zero byte, so split the bytes (as pairs of hex
    -- digits) there and convert every argument back to text.
    ARRAY(SELECT pg_catalog.convert_from(pg_catalog.decode(arg[1], 'hex'), pg_catalog.getdatabaseencoding())
        FROM pg_catalog.regexp_matches(pg_catalog.encode(tgargs, 'hex'), '((?:..)*?)00', 'g') AS arg) AS custom_tgargs,
{% if datlastsysoid %}
    (CASE WHEN t.oid <= {{ datlastsysoid}}::oid THEN true ElSE false END) AS is_sys_trigger,
{% endif %}
    (CASE WHEN tgconstraint != 0::OID THEN true ElSE false END) AS is_constraint_trigger,
    tgoldtable,
    tgnewtable,
    p.pronamespace = cl.relnamespace AS is_function_in_table_schema,
    -- Schema of the trigger function, unless that is the schema of the
    -- trigger's own table
    (SELECT fn.nspname FROM pg_catalog.pg_namespace fn
        WHERE fn.oid = p.pronamespace AND fn.oid != cl.relnamespace) AS function_schema,
    -- Table named by FROM in a constraint trigger, and its schema unless that
    -- is the schema of the trigger's own table
    (SELECT relname FROM pg_catalog.pg_class WHERE oid = tgconstrrelid) AS constraint_table,
    (SELECT cn.nspname FROM pg_catalog.pg_class cr
        JOIN pg_catalog.pg_namespace cn ON cn.oid = cr.relnamespace
        WHERE cr.oid = tgconstrrelid AND cn.oid != cl.relnamespace) AS constraint_schema
FROM pg_catalog.pg_trigger t
    JOIN pg_catalog.pg_class cl ON cl.oid=tgrelid
    JOIN pg_catalog.pg_namespace na ON na.oid=relnamespace
    LEFT OUTER JOIN pg_catalog.pg_description des ON (des.objoid=t.oid AND des.classoid='pg_trigger'::regclass)
    LEFT OUTER JOIN pg_catalog.pg_proc p ON p.oid=t.tgfoid
    LEFT OUTER JOIN pg_catalog.pg_language l ON l.oid=p.prolang
WHERE NOT tgisinternal
    AND tgrelid = {{tid}}::OID
    AND tgpackageoid = 0
{% if trid %}
    AND t.oid = {{trid}}::OID
{% endif %}
ORDER BY tgname;
