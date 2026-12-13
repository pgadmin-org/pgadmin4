##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import re

from flask import render_template

from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils

TEMPLATE_PATH = 'subscriptions/sql/#190000#/'

BASE_DATA = {
    'name': 'test_sub', 'pub': ['test_pub'], 'enabled': False,
    'connect': False, 'create_slot': False, 'binary': False,
    'streaming': 'off', 'two_phase': False, 'disable_on_error': False,
    'run_as_owner': False, 'password_required': True, 'origin': 'any',
    'failover': False,
}

OLD_DATA = {
    'name': 'test_sub', 'enabled': False, 'retain_dead_tuples': False,
    'max_retention_duration': 0, 'wal_receiver_timeout': '-1',
    'server': None,
}


def _flatten(sql):
    return re.sub(r'\s+', ' ', sql).strip()


class SubscriptionPG19TemplatesTestCase(BaseTestGenerator):
    """Render the PostgreSQL 19 subscription templates, which do not
    need a PostgreSQL 19 server to be checked."""

    scenarios = [
        ('Create with a foreign server and the new options', dict(
            template='create.sql',
            data=dict(BASE_DATA, server='test_fs', retain_dead_tuples=True,
                      max_retention_duration=60000,
                      wal_receiver_timeout='30s'),
            expected=[
                'CREATE SUBSCRIPTION test_sub SERVER test_fs '
                'PUBLICATION test_pub',
                'failover = false, retain_dead_tuples = true, '
                'max_retention_duration = 60000, '
                "wal_receiver_timeout = '30s');",
            ],
            not_expected=['CONNECTION'],
        )),
        ('Create with a connection string and default new options', dict(
            template='create.sql',
            data=dict(BASE_DATA, host='192.0.2.1', port=5432,
                      username='test_user', db='test_db',
                      retain_dead_tuples=False, max_retention_duration=0,
                      wal_receiver_timeout='-1'),
            expected=[
                "CONNECTION 'host=192.0.2.1 port=5432 user=test_user "
                "dbname=test_db'",
                "origin = 'any', failover = false);",
            ],
            not_expected=['SERVER', 'retain_dead_tuples',
                          'max_retention_duration',
                          'wal_receiver_timeout'],
        )),
        ('Update the new options', dict(
            template='update.sql',
            data={'retain_dead_tuples': True,
                  'max_retention_duration': '1000',
                  'wal_receiver_timeout': '1min'},
            expected=[
                'ALTER SUBSCRIPTION test_sub SET (retain_dead_tuples = '
                'true, max_retention_duration = 1000, '
                "wal_receiver_timeout = '1min');",
            ],
            not_expected=['SERVER'],
        )),
        ('Reset the WAL receiver timeout', dict(
            template='update.sql',
            o_data=dict(OLD_DATA, wal_receiver_timeout='30s'),
            data={'wal_receiver_timeout': ''},
            expected=[
                "ALTER SUBSCRIPTION test_sub SET "
                "(wal_receiver_timeout = '-1');",
            ],
            not_expected=[],
        )),
        ('Unchanged options produce nothing', dict(
            template='update.sql',
            data={'max_retention_duration': '0',
                  'wal_receiver_timeout': '-1'},
            expected=[],
            not_expected=['ALTER SUBSCRIPTION'],
        )),
        ('Change the foreign server', dict(
            template='update.sql',
            o_data=dict(OLD_DATA, server='test_fs'),
            data={'server': 'Test FS2'},
            expected=['ALTER SUBSCRIPTION test_sub SERVER "Test FS2";'],
            not_expected=['CONNECTION', 'SET ('],
        )),
        ('Switch to a foreign server after editing the host', dict(
            template='update.sql',
            o_data=dict(OLD_DATA, host='192.0.2.1', port='5432',
                        username='test_user', db='test_db'),
            data={'server': 'test_fs', 'host': '192.0.2.2'},
            expected=['ALTER SUBSCRIPTION test_sub SERVER test_fs;'],
            not_expected=['CONNECTION'],
        )),
        ('Switch from a foreign server to a connection string', dict(
            template='update.sql',
            # The view copies the new connection settings into o_data.
            o_data=dict(OLD_DATA, server='test_fs', host='192.0.2.2',
                        port=5432, username='test_user', db='test_db'),
            data={'server': None, 'host': '192.0.2.2', 'port': 5432,
                  'username': 'test_user', 'db': 'test_db'},
            expected=["ALTER SUBSCRIPTION test_sub CONNECTION "
                      "'host=192.0.2.2 port=5432 user=test_user "
                      "dbname=test_db';"],
            not_expected=['SERVER'],
        )),
        ('Refresh sequences after switching to a foreign server', dict(
            template='update.sql',
            o_data=dict(OLD_DATA, enabled=True),
            data={'server': 'test_fs', 'refresh_seq': True},
            expected=['ALTER SUBSCRIPTION test_sub SERVER test_fs; '
                      'ALTER SUBSCRIPTION test_sub REFRESH SEQUENCES;'],
            not_expected=['CONNECTION', 'REFRESH PUBLICATION'],
        )),
    ]

    def setUp(self):
        super().setUp()
        self.conn = utils.get_db_connection(
            self.server['db'], self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'], self.server['sslmode'])

    def runTest(self):
        kwargs = {'data': self.data, 'conn': self.conn}
        if self.template == 'update.sql':
            kwargs['o_data'] = dict(getattr(self, 'o_data', OLD_DATA))
        with self.app.app_context():
            sql = _flatten(render_template(TEMPLATE_PATH + self.template,
                                           **kwargs))
        if not self.expected:
            self.assertEqual(sql, '')
        for expected in self.expected:
            self.assertIn(expected, sql)
        for not_expected in self.not_expected:
            self.assertNotIn(not_expected, sql)

    def tearDown(self):
        self.conn.close()
