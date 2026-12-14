SELECT ct.oid,
    conname as name,
    NOT convalidated as convalidated,
    description as comment
FROM pg_catalog.pg_constraint ct
LEFT OUTER JOIN pg_catalog.pg_description des ON (des.objoid=ct.oid AND des.classoid='pg_constraint'::regclass)
WHERE contype='f' AND
    conrelid = {{tid}}::oid AND
    NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_constraint pc
        WHERE pc.oid = ct.conparentid AND pc.conrelid = ct.conrelid
    )
ORDER BY conname
