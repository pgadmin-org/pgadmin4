##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Unit tests for VacuumSettings, which builds the table and TOAST table
vacuum settings grids, offering only the storage parameters the server
version accepts (#11044).
"""

from unittest.mock import MagicMock

from pgadmin.browser.server_groups.servers.databases.schemas.utils \
    import VacuumSettings
from pgadmin.utils.route import BaseTestGenerator

# The defaults pg_show_all_settings() would return, as (setting, vartype),
# keyed by configuration parameter name.
SERVER_SETTINGS = {
    'autovacuum_analyze_scale_factor': ('0.1', 'real'),
    'autovacuum_analyze_threshold': ('50', 'integer'),
    'autovacuum_freeze_max_age': ('200000000', 'integer'),
    'autovacuum_max_parallel_workers': ('0', 'integer'),
    'autovacuum_vacuum_cost_delay': ('2', 'real'),
    'autovacuum_vacuum_cost_limit': ('-1', 'integer'),
    'autovacuum_vacuum_insert_scale_factor': ('0.2', 'real'),
    'autovacuum_vacuum_insert_threshold': ('1000', 'integer'),
    'autovacuum_vacuum_max_threshold': ('100000000', 'integer'),
    'autovacuum_vacuum_scale_factor': ('0.2', 'real'),
    'autovacuum_vacuum_threshold': ('50', 'integer'),
    'vacuum_freeze_min_age': ('50000000', 'integer'),
    'vacuum_freeze_table_age': ('150000000', 'integer'),
    'vacuum_max_eager_freeze_failure_rate': ('0.03', 'real'),
    'vacuum_truncate': ('on', 'bool'),
}

# Configuration parameters that exist only from the given version.
SETTING_MIN_VERSION = {
    'autovacuum_vacuum_insert_scale_factor': 130000,
    'autovacuum_vacuum_insert_threshold': 130000,
    'autovacuum_vacuum_max_threshold': 180000,
    'vacuum_max_eager_freeze_failure_rate': 180000,
    'vacuum_truncate': 180000,
    'autovacuum_max_parallel_workers': 190000,
}

NEW_TABLE_PARAMS = {
    'vacuum_truncate', 'autovacuum_vacuum_insert_threshold',
    'autovacuum_vacuum_insert_scale_factor',
    'autovacuum_vacuum_max_threshold',
    'vacuum_max_eager_freeze_failure_rate', 'autovacuum_parallel_workers'
}


def _make_conn(version):
    """Return a mock connection to a server of the given version."""
    conn = MagicMock()
    conn.manager.version = version

    def execute_dict(sql):
        rows = [
            {'name': name, 'setting': setting, 'vartype': vartype}
            for name, (setting, vartype) in sorted(SERVER_SETTINGS.items())
            if "'{0}'".format(name) in sql and
            version >= SETTING_MIN_VERSION.get(name, 0)
        ]
        return True, {'rows': rows}

    conn.execute_dict.side_effect = execute_dict
    return conn


class _Settings(VacuumSettings):
    def __init__(self, conn, sid):
        self.conn = conn
        self.manager = MagicMock()
        self.manager.sid = sid


class TestVacuumSettingsVersionGating(BaseTestGenerator):
    """The grid offers only the storage parameters the server accepts."""

    scenarios = [
        ('Table settings on PostgreSQL 12',
         dict(version=120000, setting_type='table',
              expected_new={'vacuum_truncate'})),
        ('Table settings on PostgreSQL 17',
         dict(version=170000, setting_type='table',
              expected_new={'vacuum_truncate',
                            'autovacuum_vacuum_insert_threshold',
                            'autovacuum_vacuum_insert_scale_factor'})),
        ('Table settings on PostgreSQL 18',
         dict(version=180000, setting_type='table',
              expected_new=NEW_TABLE_PARAMS - {
                  'autovacuum_parallel_workers'})),
        ('Table settings on PostgreSQL 19',
         dict(version=190000, setting_type='table',
              expected_new=NEW_TABLE_PARAMS)),
        ('TOAST settings on PostgreSQL 19',
         dict(version=190000, setting_type='toast',
              expected_new=NEW_TABLE_PARAMS - {
                  'autovacuum_parallel_workers'})),
    ]

    def runTest(self):
        sid = 'vacuum-unit-{0}-{1}'.format(self.version, self.setting_type)
        VacuumSettings.vacuum_settings.pop(sid, None)

        with self.app.app_context():
            rows = VacuumSettings().fetch_default_vacuum_settings(
                _make_conn(self.version), sid, self.setting_type)
        VacuumSettings.vacuum_settings.pop(sid, None)

        names = {row['name'] for row in rows}
        self.assertEqual(names & NEW_TABLE_PARAMS, self.expected_new)
        self.assertIn('autovacuum_vacuum_threshold', names)
        self.assertEqual(
            'autovacuum_analyze_threshold' in names,
            self.setting_type == 'table')

        # Rows are ordered by configuration parameter name, as before
        self.assertEqual(rows[0]['name'],
                         'autovacuum_analyze_scale_factor'
                         if self.setting_type == 'table' else
                         'autovacuum_freeze_max_age')
        self.assertEqual(rows[-1]['name'], 'vacuum_truncate')

        by_name = {row['name']: row for row in rows}
        truncate = by_name['vacuum_truncate']
        self.assertEqual(truncate['column_type'], 'boolean')
        # vacuum_truncate only became a configuration parameter in 18
        self.assertEqual(truncate['setting'],
                         'true' if self.version >= 180000 else None)
        self.assertEqual(
            by_name['autovacuum_vacuum_scale_factor']['setting'], 0.2)
        self.assertEqual(
            by_name['autovacuum_vacuum_threshold']['setting'], 50)
        # autovacuum_vacuum_cost_delay is a real, so the grid must accept
        # fractional values such as 2.5
        self.assertEqual(
            by_name['autovacuum_vacuum_cost_delay']['column_type'], 'number')


class TestVacuumSettingsParse(BaseTestGenerator):
    """Values are read from the reloptions of the table and TOAST table."""

    scenarios = [
        ('Table reloptions',
         dict(setting_type='table',
              result={'reloptions': [
                  'fillfactor=80', 'vacuum_truncate=off',
                  'autovacuum_vacuum_cost_delay=2.5',
                  'autovacuum_vacuum_max_threshold=-1'],
                  'toast_reloptions': ['vacuum_truncate=true']},
              expected={'vacuum_truncate': 'false',
                        'autovacuum_vacuum_cost_delay': 2.5,
                        'autovacuum_vacuum_max_threshold': -1},
              custom=True)),
        ('TOAST reloptions',
         dict(setting_type='toast',
              result={'reloptions': ['autovacuum_vacuum_threshold=10'],
                      'toast_reloptions': [
                          'vacuum_truncate=yes',
                          'vacuum_max_eager_freeze_failure_rate=0.05']},
              expected={'vacuum_truncate': 'true',
                        'vacuum_max_eager_freeze_failure_rate': 0.05},
              custom=True)),
        ('No vacuum reloptions',
         dict(setting_type='table',
              result={'reloptions': ['fillfactor=80'],
                      'toast_reloptions': None},
              expected={}, custom=False)),
    ]

    def runTest(self):
        sid = 'vacuum-unit-parse-{0}'.format(self.setting_type)
        VacuumSettings.vacuum_settings.pop(sid, None)
        settings = _Settings(_make_conn(180000), sid)

        with self.app.app_context():
            rows = settings.parse_vacuum_data(
                settings.conn, self.result, self.setting_type)
            custom = settings.has_custom_vacuum_settings(
                self.result, self.setting_type)
        VacuumSettings.vacuum_settings.pop(sid, None)

        values = {row['name']: row['value'] for row in rows if 'value' in row}
        self.assertEqual(values, self.expected)
        self.assertEqual(custom, self.custom)


class TestVacuumSettingsCacheVersion(BaseTestGenerator):
    """Cached rows are rebuilt when the server version changes, such as
    after the server is upgraded whilst pgAdmin is running."""

    scenarios = [
        ('Cache rebuilt after a server upgrade', dict()),
    ]

    def runTest(self):
        sid = 'vacuum-unit-cache'
        VacuumSettings.vacuum_settings.pop(sid, None)

        with self.app.app_context():
            before = VacuumSettings().fetch_default_vacuum_settings(
                _make_conn(170000), sid, 'table')
            after = VacuumSettings().fetch_default_vacuum_settings(
                _make_conn(180000), sid, 'table')
        VacuumSettings.vacuum_settings.pop(sid, None)

        self.assertNotIn('autovacuum_vacuum_max_threshold',
                         {row['name'] for row in before})
        self.assertIn('autovacuum_vacuum_max_threshold',
                      {row['name'] for row in after})
