-- Role: "Role3_$%{}[]()&*^!@""'`\/#"
-- DROP ROLE IF EXISTS "Role3_$%{}[]()&*^!@""'`\/#";

CREATE ROLE "Role3_$%{}[]()&*^!@""'`\/#" WITH
  NOLOGIN
  NOSUPERUSER
  INHERIT
  NOCREATEDB
  NOCREATEROLE
  NOREPLICATION
  NOBYPASSRLS;

ALTER ROLE "Role3_$%{}[]()&*^!@""'`\/#" SET search_path TO '';

ALTER ROLE "Role3_$%{}[]()&*^!@""'`\/#" IN DATABASE postgres SET search_path TO pg_catalog, '', "x, "", y";
