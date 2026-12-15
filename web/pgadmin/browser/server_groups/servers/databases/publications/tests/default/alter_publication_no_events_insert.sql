-- Publication: test_publication_no_events

-- DROP PUBLICATION IF EXISTS test_publication_no_events;

CREATE PUBLICATION test_publication_no_events
    FOR ALL TABLES
    WITH (publish = 'insert', publish_via_partition_root = true);
