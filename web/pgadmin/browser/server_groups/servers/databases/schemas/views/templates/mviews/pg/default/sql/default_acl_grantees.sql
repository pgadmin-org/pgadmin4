{# ===== Roles, other than the owner and the creating role, that the creating role's default privileges give privileges on a new materialised view ===== #}
SELECT DISTINCT
    CASE WHEN a.grantee = 0 THEN 'PUBLIC'
        ELSE pg_catalog.pg_get_userbyid(a.grantee) END AS grantee
FROM pg_catalog.pg_default_acl d
    CROSS JOIN LATERAL pg_catalog.aclexplode(d.defaclacl) a
WHERE d.defaclrole = (SELECT oid FROM pg_catalog.pg_roles WHERE rolname = current_user)
    AND d.defaclobjtype = 'r'
    AND (d.defaclnamespace = 0 OR d.defaclnamespace = (
        SELECT oid FROM pg_catalog.pg_namespace
        WHERE nspname = {{ schema|qtLiteral(conn) }}))
    AND a.grantee <> d.defaclrole
    AND a.grantee IS DISTINCT FROM (
        SELECT oid FROM pg_catalog.pg_roles
        WHERE rolname = {{ owner|qtLiteral(conn) }})
ORDER BY grantee;
