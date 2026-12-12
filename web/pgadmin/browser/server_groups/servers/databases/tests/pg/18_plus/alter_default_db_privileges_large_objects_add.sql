-- Database: test_db_large_objects_defacl

-- DROP DATABASE IF EXISTS test_db_large_objects_defacl;

CREATE DATABASE test_db_large_objects_defacl
    WITH
    OWNER = <OWNER>
    ENCODING = 'UTF8'
    LC_COLLATE = 'C'
    LC_CTYPE = 'C'
    LOCALE_PROVIDER = 'libc'
    TABLESPACE = pg_default
    CONNECTION LIMIT = -1
    IS_TEMPLATE = False;

ALTER DEFAULT PRIVILEGES FOR ROLE <OWNER>
GRANT SELECT ON LARGE OBJECTS TO PUBLIC;
