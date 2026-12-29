##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A new foreign key can name the columns that ON DELETE SET NULL or
SET DEFAULT changes (#6393).

PostgreSQL 15 added the column list. The dialog sends it as
'confdelsetcols', and the SQL of the new foreign key has to carry it.
"""

import json
import uuid

from pgadmin.browser.server_groups.servers.databases.schemas.tests import \
    utils as schema_utils
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils


class ForeignKeyCreateDeleteSetColumnsMsqlTestCase(BaseTestGenerator):
    """Fetch the SQL of a new foreign key whose ON DELETE action names a
    subset of its columns."""

    scenarios = [
        ('New foreign key with ON DELETE SET NULL on a column',
         dict(action='n', sql='ON DELETE SET NULL (author_id)')),
        ('New foreign key with ON DELETE SET DEFAULT on a column',
         dict(action='d', sql='ON DELETE SET DEFAULT (author_id)')),
        ('New foreign key with ON DELETE SET NULL on every column',
         dict(action='n', sql='ON DELETE SET NULL\n', set_cols=[])),
        ('The column list is left out for an action that does not use it',
         dict(action='c', sql='ON DELETE CASCADE', not_in='(author_id)')),
    ]

    def setUp(self):
        super().setUp()
        if self.server_information['server_version'] < 150000:
            self.skipTest('Requires PostgreSQL 15 or later.')

        self.db_name = parent_node_dict["database"][-1]["db_name"]
        schema_info = parent_node_dict["schema"][-1]
        self.server_id = schema_info["server_id"]
        self.db_id = schema_info["db_id"]
        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.server_id, self.db_id)
        if not db_con['data']["connected"]:
            raise Exception("Could not connect to database.")

        self.schema_id = schema_info["schema_id"]
        self.schema_name = schema_info["schema_name"]
        if not schema_utils.verify_schemas(self.server, self.db_name,
                                           self.schema_name):
            raise Exception("Could not find the schema.")

        suffix = str(uuid.uuid4())[1:8]
        self.ref_table = "fk_newcols_ref_%s" % suffix
        self.local_table = "fk_newcols_local_%s" % suffix

        connection = utils.get_db_connection(
            self.db_name, self.server['username'], self.server['db_password'],
            self.server['host'], self.server['port'], self.server['sslmode'])
        try:
            cursor = connection.cursor()
            cursor.execute(
                "CREATE TABLE {0}.{1} (id int, pid int, "
                "PRIMARY KEY (id, pid))".format(self.schema_name,
                                                self.ref_table))
            cursor.execute(
                "CREATE TABLE {0}.{1} (tenant_id int, "
                "author_id int DEFAULT 0)".format(self.schema_name,
                                                  self.local_table))
            cursor.execute(
                "SELECT c.oid FROM pg_catalog.pg_class c WHERE "
                "c.relname = %s", (self.local_table,))
            self.table_id = cursor.fetchone()[0]
            cursor.execute(
                "SELECT c.oid FROM pg_catalog.pg_class c WHERE "
                "c.relname = %s", (self.ref_table,))
            self.ref_table_id = cursor.fetchone()[0]
            connection.commit()
        finally:
            connection.close()

    def runTest(self):
        set_cols = getattr(self, 'set_cols', ['author_id'])
        data = {
            'name': 'fk_newcols',
            'columns': [
                {'local_column': 'tenant_id', 'referenced': 'id',
                 'references': self.ref_table_id},
                {'local_column': 'author_id', 'referenced': 'pid',
                 'references': self.ref_table_id},
            ],
            'confupdtype': 'a',
            'confdeltype': self.action,
            'confdelsetcols': set_cols,
            'confmatchtype': False,
            'autoindex': False,
        }
        url = '/browser/foreign_key/msql/{0}/{1}/{2}/{3}/{4}/'.format(
            utils.SERVER_GROUP, self.server_id, self.db_id, self.schema_id,
            self.table_id)
        response = self.tester.get(
            url, query_string={k: json.dumps(v) for k, v in data.items()},
            follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        sql = response.json['data']
        self.assertIn(self.sql, sql)
        if getattr(self, 'not_in', None):
            self.assertNotIn(self.not_in, sql)

    def tearDown(self):
        connection = utils.get_db_connection(
            self.db_name, self.server['username'], self.server['db_password'],
            self.server['host'], self.server['port'], self.server['sslmode'])
        try:
            cursor = connection.cursor()
            cursor.execute("DROP TABLE IF EXISTS {0}.{1}, {0}.{2}".format(
                self.schema_name, self.local_table, self.ref_table))
            connection.commit()
        finally:
            connection.close()
        database_utils.disconnect_database(self, self.server_id, self.db_id)
