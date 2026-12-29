##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""poll() reports the statements of a query that created, altered or dropped
database objects, so that the Object Explorer can be updated (#8250)."""

import json
import secrets
from unittest.mock import MagicMock, patch

import pgadmin.tools.sqleditor as sqleditor
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.tools.sqleditor.command import QueryToolCommand
from pgadmin.tools.sqleditor.tests.execute_query_test_utils \
    import async_poll
from pgadmin.utils.driver.psycopg3.connection import Connection, \
    _get_object_command
from pgadmin.utils.driver.psycopg3.cursor import AsyncDictCursor
from pgadmin.utils.preferences import Preferences
from pgadmin.utils.route import BaseTestGenerator
from psycopg.pq import ExecStatus
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

TX_STATUS_IDLE = 0
TX_STATUS_INTRANS = 2


class PollObjectChangesTest(BaseTestGenerator):
    """Every query is run in a schema of its own, given as {0}."""

    scenarios = [
        ('CREATE TABLE', dict(
            sql='CREATE TABLE {0}.t (id int)', commands=['CREATE TABLE'])),
        ('Every statement of a script, without repeating any', dict(
            sql='CREATE TABLE {0}.t (id int); CREATE TABLE {0}.u (id int); '
                'ALTER TABLE {0}.t ADD c int; DROP TABLE {0}.u; SELECT 1',
            commands=['CREATE TABLE', 'ALTER TABLE', 'DROP TABLE'])),
        ('CREATE TABLE AS', dict(
            sql='CREATE TABLE {0}.t AS SELECT 1 AS a',
            commands=['CREATE TABLE AS'])),
        ('SELECT INTO', dict(
            sql='SELECT 1 AS a INTO {0}.t', commands=['CREATE TABLE AS'])),
        ('CREATE MATERIALIZED VIEW', dict(
            sql='CREATE MATERIALIZED VIEW {0}.v AS SELECT 1 AS a',
            commands=['CREATE TABLE AS'])),
        ('Changes in an open transaction', dict(
            sql='BEGIN; CREATE TABLE {0}.t (id int)',
            commands=['CREATE TABLE'], transaction_status=TX_STATUS_INTRANS)),
        ('Another transaction is open after the changes were committed', dict(
            sql='BEGIN; CREATE TABLE {0}.t (id int); COMMIT; '
                'BEGIN; CREATE TABLE {0}.u (id int); DROP TABLE {0}.t',
            committed=['CREATE TABLE'],
            commands=['CREATE TABLE', 'DROP TABLE'],
            transaction_status=TX_STATUS_INTRANS)),
        ('Several transactions were committed', dict(
            sql='BEGIN; CREATE TABLE {0}.t (id int); COMMIT; '
                'BEGIN; CREATE TABLE {0}.u (id int); DROP TABLE {0}.t; '
                'COMMIT',
            committed=['CREATE TABLE', 'DROP TABLE'], commands=[])),
        ('A commit without any changes', dict(
            sql='BEGIN; SELECT 1; COMMIT', committed=[], commands=[])),
        ('A rolled back transaction', dict(
            sql='BEGIN; CREATE TABLE {0}.t (id int); ROLLBACK',
            commands=['CREATE TABLE'])),
        ('SELECT', dict(sql='SELECT 1 AS a', commands=None)),
        ('SELECT without any columns', dict(sql='SELECT', commands=None)),
        ('Changes to rows', dict(
            sql='UPDATE {0}.existing SET id = 2; DELETE FROM {0}.existing',
            commands=None)),
        ('A statement fails after others were committed', dict(
            sql='BEGIN; CREATE TABLE {0}.t (id int); SELECT 1; COMMIT; '
                'SELECT 1/0', committed=['CREATE TABLE'], commands=[],
            fails=True)),
        ('The only statement fails', dict(
            sql='CREATE TABLE {0}.existing (id int)', commands=None,
            fails=True)),
        ('Ignored DDL tag is not reported', dict(
            sql='ALTER DEFAULT PRIVILEGES IN SCHEMA {0} '
                'GRANT SELECT ON TABLES TO PUBLIC',
            commands=None)),
        ('Nothing is collected or sent when the preference is off', dict(
            sql='CREATE TABLE {0}.t (id int)', commands=None,
            preference=False)),
        ('Nothing is sent on failure after commit when the preference is off',
         dict(
             sql='BEGIN; CREATE TABLE {0}.t (id int); COMMIT; SELECT 1/0',
             commands=None, fails=True, preference=False)),
    ]

    def setUp(self):
        database_info = parent_node_dict["database"][-1]
        self.server_id = database_info["server_id"]
        self.db_id = database_info["db_id"]
        db_con = database_utils.connect_database(
            self, utils.SERVER_GROUP, self.server_id, self.db_id)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to the database.")

        self.schema = 'object_changes_{0}'.format(
            secrets.choice(range(1, 9999999)))
        self.trans_id = str(secrets.choice(range(1, 9999999)))
        response = self.tester.post(
            '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'.format(
                self.trans_id, utils.SERVER_GROUP, self.server_id,
                self.db_id),
            data=json.dumps({"dbname": database_info["db_name"]}))
        self.assertEqual(response.status_code, 200)
        self._execute('CREATE SCHEMA {0}; CREATE TABLE {0}.existing (id int)')

    def tearDown(self):
        self._execute('ROLLBACK; DROP SCHEMA IF EXISTS {0} CASCADE')
        self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        database_utils.disconnect_database(self, self.server_id, self.db_id)

    def runTest(self):
        pref = getattr(self, 'preference', True)
        if pref:
            with patch(
                'pgadmin.tools.sqleditor.utils.start_running_query'
                '.get_refresh_object_explorer',
                return_value=True
            ), patch(
                'pgadmin.tools.sqleditor.get_refresh_object_explorer',
                return_value=True
            ):
                data = self._execute(self.sql, getattr(self, 'fails', False))
        else:
            # Uses the real preference (off by default) without patching.
            data = self._execute(self.sql, getattr(self, 'fails', False))

        if self.commands is None:
            self.assertNotIn('object_changes', data)
        else:
            expected = {
                'sid': self.server_id,
                'did': self.db_id,
                'commands': self.commands,
                'committed': getattr(self, 'committed', None)
            }
            self.assertEqual(data.get('object_changes'), expected)
        self.assertEqual(data['transaction_status'],
                         getattr(self, 'transaction_status', TX_STATUS_IDLE))

    def _execute(self, sql, fails=False):
        response = self.tester.post(
            '/sqleditor/query_tool/start/{0}'.format(self.trans_id),
            data=json.dumps({"sql": sql.format(self.schema)}),
            content_type='html/json')
        self.assertEqual(response.status_code, 200)
        response = async_poll(
            tester=self.tester,
            poll_url='/sqleditor/poll/{0}'.format(self.trans_id))
        response = json.loads(response.data.decode('utf-8'))
        self.assertEqual(response['success'], 0 if fails else 1)
        return response['data']


class ObjectChangesUnitTest(BaseTestGenerator):
    """Unit tests for preference gating and command-tag filtering (#8250)."""

    scenarios = [
        ('Preference defaults to off and skips collection and reporting',
         dict(test='preference_off')),
        ('Ignored tags such as ALTER SYSTEM are skipped',
         dict(test='ignored_tags')),
        ('AsyncDictCursor skips recording statements when tracking is off',
         dict(test='cursor_tracking')),
        ('Connection.poll skips collecting commands when tracking is off',
         dict(test='connection_tracking')),
    ]

    def runTest(self):
        getattr(self, f'_test_{self.test}')()

    def _test_preference_off(self):
        with self.app.app_context():
            pref = Preferences.module('sqleditor').preference(
                'refresh_object_explorer')
            self.assertFalse(pref.default)

        conn = MagicMock()
        trans_obj = MagicMock(spec=QueryToolCommand)
        trans_obj.sid = 1
        trans_obj.did = 5
        with patch('pgadmin.tools.sqleditor.get_refresh_object_explorer',
                   return_value=False):
            self.assertIsNone(sqleditor.get_object_changes(conn, trans_obj))
        conn.object_commands.assert_not_called()
        conn.committed_object_commands.assert_not_called()

    def _test_ignored_tags(self):
        for tag in ('ALTER SYSTEM', 'ALTER DEFAULT PRIVILEGES',
                    'CREATE CONVERSION', 'CREATE ACCESS METHOD',
                    'CREATE OPERATOR CLASS', 'CREATE OPERATOR FAMILY',
                    'CREATE TRANSFORM'):
            self.assertIsNone(_get_object_command(tag, False))

        self.assertEqual(_get_object_command('CREATE TABLE', False),
                         'CREATE TABLE')
        self.assertEqual(_get_object_command('CREATE RESOURCE GROUP', False),
                         'CREATE RESOURCE GROUP')
        self.assertEqual(_get_object_command('CREATE DIRECTORY', False),
                         'CREATE DIRECTORY')
        self.assertEqual(_get_object_command('COMMIT PREPARED', False),
                         'COMMIT PREPARED')
        self.assertIsNone(_get_object_command('ROLLBACK PREPARED', False))
        self.assertEqual(_get_object_command('SELECT 3', False),
                         'CREATE TABLE AS')
        self.assertIsNone(_get_object_command('SELECT 3', True))

    def _test_cursor_tracking(self):
        res = MagicMock()
        res.command_status = b'CREATE TABLE'
        res.status = ExecStatus.COMMAND_OK

        cur = object.__new__(AsyncDictCursor)
        cur.cursor = MagicMock()
        cur.completed_statements = ()
        cur.track_completed_statements = False
        cur._check_results([res])
        self.assertEqual(cur.completed_statements, ())

        cur.track_completed_statements = True
        cur._check_results([res])
        self.assertEqual(cur.completed_statements, [('CREATE TABLE', False)])

    def _test_connection_tracking(self):
        cur = MagicMock()
        cur.closed = False
        cur.description = None
        cur.get_rowcount.return_value = -1
        cur.statusmessage = 'CREATE TABLE'
        cur.nextset.return_value = False

        conn = object.__new__(Connection)
        conn.conn = MagicMock()
        conn.conn.info.transaction_status = 0
        conn.conn.pgconn.error_message = b''
        conn._Connection__async_cursor = cur
        conn._Connection__async_query_error = None
        conn._Connection__async_query_id = '1'
        conn._Connection__track_object_changes = False
        conn._Connection__object_commands = []
        conn._Connection__committed_object_commands = None

        with self.app.app_context():
            status, _ = conn.poll(no_result=True)
            self.assertEqual(status, 1)
            self.assertEqual(conn.object_commands(), [])
            self.assertIsNone(conn.committed_object_commands())

            conn._Connection__track_object_changes = True
            status, _ = conn.poll(no_result=True)
            self.assertEqual(status, 1)
            self.assertEqual(conn.object_commands(), ['CREATE TABLE'])
