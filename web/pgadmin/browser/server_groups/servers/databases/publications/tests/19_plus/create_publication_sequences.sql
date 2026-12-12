-- Publication: test_publication_sequences

-- DROP PUBLICATION IF EXISTS test_publication_sequences;

CREATE PUBLICATION test_publication_sequences
    FOR ALL SEQUENCES
    WITH (publish = 'insert, update, delete, truncate', publish_via_partition_root = false);
