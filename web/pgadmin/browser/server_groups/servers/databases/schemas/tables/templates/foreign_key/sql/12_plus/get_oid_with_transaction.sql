SELECT ct.oid,
    ct.conname as name,
    NOT convalidated as convalidated
FROM pg_catalog.pg_constraint ct
WHERE contype='f' AND
    conrelid = {{tid}}::oid AND
    NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_constraint pc
        WHERE pc.oid = ct.conparentid AND pc.conrelid = ct.conrelid
    )
ORDER BY ct.oid DESC LIMIT 1;
