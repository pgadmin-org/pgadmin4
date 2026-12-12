-- Publication: test_publication_except

-- DROP PUBLICATION IF EXISTS test_publication_except;

CREATE PUBLICATION test_publication_except
    FOR ALL TABLES EXCEPT (TABLE ONLY public.test_table_pub_except_1, TABLE ONLY public.test_table_pub_except_2), ALL SEQUENCES
    WITH (publish = 'insert, update, delete, truncate', publish_via_partition_root = false);
