SELECT ct.oid,
    conname as name,
    NOT convalidated as convalidated,
    description as comment
FROM pg_catalog.pg_constraint ct
JOIN pg_catalog.pg_class cr ON cr.oid=ct.confrelid
LEFT OUTER JOIN pg_catalog.pg_description des ON (des.objoid=ct.oid AND des.classoid='pg_constraint'::regclass)
WHERE contype='f' AND
    conrelid = {{tid}}::oid AND
    (ct.conparentid = 0 OR NOT cr.relispartition)
ORDER BY conname
