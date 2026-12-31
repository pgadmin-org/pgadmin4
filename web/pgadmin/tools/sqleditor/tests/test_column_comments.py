##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json
import secrets

from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils
from pgadmin.tools.sqleditor.tests.execute_query_test_utils \
    import async_poll

SQL = (
    "CREATE TEMP TABLE column_comments_test (id int, note text, plain int);"
    "COMMENT ON TABLE column_comments_test IS 'The table';"
    "COMMENT ON COLUMN column_comments_test.note IS 'A ''quoted'' note';"
    "SELECT id, note, plain, 1 AS calc FROM column_comments_test;"
)


class TestColumnComments(BaseTestGenerator):
    """Check the column comments shown in the Single Record View."""

    scenarios = [
        ('Comments of the result set columns are returned', dict(
            table_oids=None, expected_status=200,
            expected=[(2, "A 'quoted' note")])),
        ('No tables give no comments', dict(
            table_oids=[], expected_status=200, expected=[])),
        ('Table OIDs that are not numbers are rejected', dict(
            table_oids=['1); DROP TABLE x; --'], expected_status=400)),
        ('Table OIDs out of range are rejected', dict(
            table_oids=[-1], expected_status=400)),
        ('Table OIDs that are not a list are rejected', dict(
            table_oids=1, expected_status=400)),
        ('An unknown transaction is reported', dict(
            table_oids=[1], bad_trans_id=True, expected_status=404)),
    ]

    bad_trans_id = False

    def setUp(self):
        database_info = parent_node_dict["database"][-1]
        self.db_name = database_info["db_name"]
        self.server_id = database_info["server_id"]
        self.db_id = database_info["db_id"]
        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.server_id, self.db_id)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to the database.")

        self.trans_id = str(secrets.choice(range(1, 9999999)))
        url = '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'.format(
            self.trans_id, utils.SERVER_GROUP, self.server_id, self.db_id)
        response = self.tester.post(url, data=json.dumps({
            "dbname": self.db_name
        }))
        self.assertEqual(response.status_code, 200)

    def runTest(self):
        response = self.tester.post(
            '/sqleditor/query_tool/start/{0}'.format(self.trans_id),
            data=json.dumps({"sql": SQL}), content_type='html/json')
        self.assertEqual(response.status_code, 200)
        response = async_poll(
            tester=self.tester,
            poll_url='/sqleditor/poll/{0}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)
        colinfo = json.loads(response.data.decode('utf-8'))['data']['colinfo']

        table_oids = self.table_oids
        if table_oids is None:
            table_oids = [colinfo[0]['table_oid']]

        response = self.tester.post(
            '/sqleditor/column_comments/{0}'.format(
                0 if self.bad_trans_id else self.trans_id),
            data=json.dumps({'table_oids': table_oids}),
            content_type='application/json')
        self.assertEqual(response.status_code, self.expected_status)

        if self.expected_status == 200:
            data = json.loads(response.data.decode('utf-8'))['data']
            self.assertEqual(
                [(r['table_column'], r['description']) for r in data],
                self.expected)

    def tearDown(self):
        response = self.tester.delete(
            '/sqleditor/close/{0}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)
        database_utils.disconnect_database(self, self.server_id, self.db_id)


class TestColumnCommentsConnection(TestColumnComments):
    """Check that the comments are not read on the connection of the user's
    queries, where a failure would abort their open transaction."""

    scenarios = [
        ('Query Tool with an aborted transaction', dict(view_data=False)),
        ('View/Edit Data', dict(view_data=True)),
    ]

    def execute(self, sql):
        response = self.tester.post(
            '/sqleditor/query_tool/start/{0}'.format(self.trans_id),
            data=json.dumps({"sql": sql}), content_type='html/json')
        self.assertEqual(response.status_code, 200)
        response = async_poll(
            tester=self.tester,
            poll_url='/sqleditor/poll/{0}'.format(self.trans_id))
        return json.loads(response.data.decode('utf-8'))

    def runTest(self):
        table = 'column_comments_{0}'.format(self.trans_id)
        res = self.execute(
            "CREATE TABLE {0} (id int PRIMARY KEY);"
            "COMMENT ON COLUMN {0}.id IS 'The key';"
            "SELECT id FROM {0};".format(table))
        table_oid = res['data']['colinfo'][0]['table_oid']

        trans_id = self.trans_id
        if self.view_data:
            trans_id = str(secrets.choice(range(1, 9999999)))
            response = self.tester.post(
                '/sqleditor/initialize/viewdata/{0}/3/table/{1}/{2}/{3}/{4}'
                .format(trans_id, utils.SERVER_GROUP, self.server_id,
                        self.db_id, table_oid))
            self.assertEqual(response.status_code, 200)
        else:
            # No other query can run on this connection until a rollback.
            self.execute("BEGIN;")
            res = self.execute("SELECT 1/0;")
            self.assertEqual(res['success'], 0)

        response = self.tester.post(
            '/sqleditor/column_comments/{0}'.format(trans_id),
            data=json.dumps({'table_oids': [table_oid]}),
            content_type='application/json')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))['data']
        self.assertEqual([r['description'] for r in data], ['The key'])

        if self.view_data:
            response = self.tester.delete(
                '/sqleditor/close/{0}'.format(trans_id))
            self.assertEqual(response.status_code, 200)
        else:
            self.execute("ROLLBACK;")
        self.execute("DROP TABLE {0};".format(table))
