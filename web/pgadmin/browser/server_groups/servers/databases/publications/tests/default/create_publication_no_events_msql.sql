CREATE PUBLICATION test_publication_no_events
    FOR ALL TABLES
    WITH (publish = '', publish_via_partition_root = true);
