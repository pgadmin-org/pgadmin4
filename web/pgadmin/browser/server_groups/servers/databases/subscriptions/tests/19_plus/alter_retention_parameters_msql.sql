ALTER SUBSCRIPTION test_create_subscription
    SET (max_retention_duration = 60000, wal_receiver_timeout = '30s');
