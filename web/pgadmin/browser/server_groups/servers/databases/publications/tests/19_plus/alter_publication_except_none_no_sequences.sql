-- Publication: test_publication_except_only

-- DROP PUBLICATION IF EXISTS test_publication_except_only;

CREATE PUBLICATION test_publication_except_only
    FOR ALL TABLES
    WITH (publish = 'insert, update, delete, truncate', publish_via_partition_root = false);
