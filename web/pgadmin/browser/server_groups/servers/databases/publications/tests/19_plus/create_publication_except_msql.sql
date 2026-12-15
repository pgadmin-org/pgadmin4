CREATE PUBLICATION test_publication_except_only
    FOR ALL TABLES EXCEPT (TABLE ONLY public.test_table_pub_except_2)
    WITH (publish = 'insert, update, delete, truncate', publish_via_partition_root = false);
