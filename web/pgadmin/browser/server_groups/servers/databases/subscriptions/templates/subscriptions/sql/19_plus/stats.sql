SELECT
    sub.subname AS {{ conn|qtIdent(_('Subscription name')) }},
    stat.latest_end_time AS {{ conn|qtIdent(_('Latest end time')) }},
    stat.latest_end_lsn AS {{ conn|qtIdent(_('Latest end lsn')) }},
    stat.last_msg_receipt_time AS {{ conn|qtIdent(_('Last message receipt')) }},
    stat.last_msg_send_time AS {{ conn|qtIdent(_('Last message send time'))}},
    sstat.apply_error_count AS {{ conn|qtIdent(_('Apply errors')) }},
    sstat.sync_table_error_count AS {{ conn|qtIdent(_('Table sync errors')) }},
    sstat.sync_seq_error_count AS {{ conn|qtIdent(_('Sequence sync errors')) }},
    sstat.confl_insert_exists AS {{ conn|qtIdent(_('Insert conflicts (exists)')) }},
    sstat.confl_update_origin_differs AS {{ conn|qtIdent(_('Update conflicts (origin differs)')) }},
    sstat.confl_update_exists AS {{ conn|qtIdent(_('Update conflicts (exists)')) }},
    sstat.confl_update_deleted AS {{ conn|qtIdent(_('Update conflicts (deleted)')) }},
    sstat.confl_update_missing AS {{ conn|qtIdent(_('Update conflicts (missing)')) }},
    sstat.confl_delete_origin_differs AS {{ conn|qtIdent(_('Delete conflicts (origin differs)')) }},
    sstat.confl_delete_missing AS {{ conn|qtIdent(_('Delete conflicts (missing)')) }},
    sstat.confl_multiple_unique_conflicts AS {{ conn|qtIdent(_('Multiple unique conflicts')) }},
    sstat.stats_reset AS {{ conn|qtIdent(_('Statistics reset')) }}
FROM pg_catalog.pg_subscription sub
LEFT JOIN pg_catalog.pg_stat_subscription stat
    ON stat.subid = sub.oid AND stat.worker_type = 'apply'
LEFT JOIN pg_catalog.pg_stat_subscription_stats sstat ON sstat.subid = sub.oid
{% if subid %}
    WHERE sub.oid = {{ subid }};
{% else %}
    WHERE sub.subdbid = {{ did }}
{% endif %}
