CREATE PUBLICATION test_publication_no_events_2
    FOR ALL TABLES
    WITH (publish = '', publish_via_partition_root = false);
