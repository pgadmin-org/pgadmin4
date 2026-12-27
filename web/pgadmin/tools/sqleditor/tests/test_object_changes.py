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

from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.tools.sqleditor.tests.execute_query_test_utils \
    import async_poll
from pgadmin.utils.route import BaseTestGenerator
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
        data = self._execute(self.sql, getattr(self, 'fails', False))
        expected = None
        if self.commands is not None:
            expected = {
                'sid': self.server_id,
                'did': self.db_id,
                'commands': self.commands,
                'committed': getattr(self, 'committed', None)
            }
        self.assertEqual(data['object_changes'], expected)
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
