SELECT
    sub.subname AS {{ conn|qtIdent(_('Subscription name')) }},
    stat.latest_end_time AS {{ conn|qtIdent(_('Latest end time')) }},
    stat.latest_end_lsn AS {{ conn|qtIdent(_('Latest end lsn')) }},
    stat.last_msg_receipt_time AS {{ conn|qtIdent(_('Last message receipt')) }},
    stat.last_msg_send_time AS {{ conn|qtIdent(_('Last message send time'))}},
    sstat.apply_error_count AS {{ conn|qtIdent(_('Apply errors')) }},
    sstat.sync_error_count AS {{ conn|qtIdent(_('Sync errors')) }},
    sstat.stats_reset AS {{ conn|qtIdent(_('Statistics reset')) }}
FROM pg_catalog.pg_subscription sub
LEFT JOIN pg_catalog.pg_stat_subscription stat
    ON stat.subid = sub.oid AND stat.relid IS NULL AND stat.leader_pid IS NULL
LEFT JOIN pg_catalog.pg_stat_subscription_stats sstat ON sstat.subid = sub.oid
{% if subid %}
    WHERE sub.oid = {{ subid }};
{% else %}
    WHERE sub.subdbid = {{ did }}
{% endif %}
