##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Schema Diff tests for changes to a generated column's expression (#11054).

PostgreSQL 17 and later change the expression in place with ALTER COLUMN
... SET EXPRESSION AS; before 17 the column has to be dropped and added
again. Either way, applying the generated SQL has to leave the two tables
identical, keeping the column's other properties, and has to recompute the
column for the rows already in the table. A new expression can use a
column that the same script adds, so the column has to be added first.
"""

import json
import secrets
import uuid

from pgadmin.utils.route import BaseSocketTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

SCHEMA_NAME = 'test_generated_column_diff'

DDL = """
CREATE SCHEMA {0};

CREATE TABLE {0}.gen_identical (
    a integer,
    b integer GENERATED ALWAYS AS (a * 2) STORED
);

CREATE TABLE {0}.gen_expr_changed (
    a integer,
    b integer NOT NULL GENERATED ALWAYS AS (a * {1}) STORED,
    c text
);

COMMENT ON COLUMN {0}.gen_expr_changed.b IS 'generated';

INSERT INTO {0}.gen_expr_changed (a, c) VALUES (5, 'row');

CREATE TABLE {0}.gen_uses_new_column (
    a integer,
    {2}
);

INSERT INTO {0}.gen_uses_new_column (a) VALUES (5);
"""

# In the source, the expression uses a column the target does not have.
SRC_USES_NEW_COLUMN = """x integer DEFAULT 1,
    b integer GENERATED ALWAYS AS (a + x) STORED"""
TAR_USES_NEW_COLUMN = "b integer GENERATED ALWAYS AS (a * 3) STORED"


class SchemaDiffGeneratedColumnTestCase(BaseSocketTestGenerator):
    """ This class tests Schema Diff against generated columns. """
    scenarios = [
        ('Schema diff comparison of generated column expressions', dict())
    ]
    SOCKET_NAMESPACE = '/schema_diff'

    def setUp(self):
        super().setUp()

        # Generated columns arrived in PostgreSQL 12.
        connection = utils.get_db_connection(self.server['db'],
                                             self.server['username'],
                                             self.server['db_password'],
                                             self.server['host'],
                                             self.server['port'],
                                             self.server['sslmode'])
        pg_cursor = connection.cursor()
        pg_cursor.execute("SHOW server_version_num")
        self.server_version = int(pg_cursor.fetchone()[0])
        connection.close()
        if self.server_version < 120000:
            self.skipTest("Generated columns not supported below PG 12")

        self.src_database = "db_gen_diff_src_%s" % str(uuid.uuid4())[1:8]
        self.tar_database = "db_gen_diff_tar_%s" % str(uuid.uuid4())[1:8]

        self.src_db_id = utils.create_database(self.server, self.src_database)
        self.tar_db_id = utils.create_database(self.server, self.tar_database)

        self.server = parent_node_dict["server"][-1]["server"]
        self.server_id = parent_node_dict["server"][-1]["server_id"]

        self.execute_sql(self.src_database,
                         DDL.format(SCHEMA_NAME, 2, SRC_USES_NEW_COLUMN))
        self.execute_sql(self.tar_database,
                         DDL.format(SCHEMA_NAME, 3, TAR_USES_NEW_COLUMN))

    def execute_sql(self, db_name, sql, fetch=False):
        """
        Run a statement batch against one of the test databases.

        :param db_name: Database to run against
        :param sql: SQL to execute
        :param fetch: Return the rows of the last statement
        """
        connection = utils.get_db_connection(db_name,
                                             self.server['username'],
                                             self.server['db_password'],
                                             self.server['host'],
                                             self.server['port'],
                                             self.server['sslmode'])
        old_isolation_level = connection.isolation_level
        utils.set_isolation_level(connection, 0)
        pg_cursor = connection.cursor()
        pg_cursor.execute(sql)
        rows = pg_cursor.fetchall() if fetch else None
        utils.set_isolation_level(connection, old_isolation_level)
        connection.commit()
        connection.close()
        return rows

    def compare(self):
        """
        Compare the two test databases and return the result.

        :return: List of compared objects
        """
        data = {
            'trans_id': self.trans_id,
            'source_sid': self.server_id,
            'source_did': self.src_db_id,
            'target_sid': self.server_id,
            'target_did': self.tar_db_id,
            'ignore_owner': 0,
            'ignore_whitespaces': 0,
            'ignore_tablespace': 0,
            'ignore_grants': 0
        }
        self.socket_client.emit('compare_database', data,
                                namespace=self.SOCKET_NAMESPACE)
        received = self.socket_client.get_received(self.SOCKET_NAMESPACE)
        response_data = received[-1]['args'][0]
        self.assertEqual(received[-1]['name'], "compare_database_success",
                         response_data)
        return response_data

    def find_object(self, response_data, title):
        """
        Pick a single compared table out of the comparison result.

        :param response_data: Result of compare()
        :param title: Table name
        :return: The compared object
        """
        for diff in response_data:
            if diff.get('type') == 'table' and diff.get('title') == title:
                return diff

        self.fail('table {0} was not compared'.format(title))

    def runTest(self):
        """ This function will test Schema Diff for generated columns. """
        self.trans_id = str(secrets.choice(range(1, 99999)))
        response = self.tester.get(
            'schema_diff/initialize/{}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)

        received = self.socket_client.get_received(self.SOCKET_NAMESPACE)
        self.assertEqual(received[0]['name'], 'connected')

        self.tester.post(
            'schema_diff/server/connect/{}'.format(self.server_id),
            data=json.dumps({'password': self.server['db_password']}),
            content_type='html/json')
        self.tester.post('schema_diff/database/connect/{0}/{1}'.format(
            self.server_id, self.src_db_id))
        self.tester.post('schema_diff/database/connect/{0}/{1}'.format(
            self.server_id, self.tar_db_id))

        response_data = self.compare()

        self.assertEqual(
            self.find_object(response_data, 'gen_identical')['status'],
            'Identical')

        changed = self.find_object(response_data, 'gen_expr_changed')
        self.assertEqual(changed['status'], 'Different')
        diff_ddl = changed['diff_ddl']
        # A generated column has no default to set; its expression is held
        # where a default would be, so it must not be mistaken for one.
        self.assertNotIn('SET DEFAULT', diff_ddl)
        if self.server_version >= 170000:
            self.assertIn('SET EXPRESSION AS ((a * 2))', diff_ddl)
            self.assertNotIn('DROP COLUMN', diff_ddl)
        else:
            self.assertIn('DROP COLUMN', diff_ddl)
            self.assertIn('GENERATED ALWAYS AS ((a * 2)) STORED', diff_ddl)

        self.execute_sql(self.tar_database, diff_ddl)

        uses_new = self.find_object(response_data, 'gen_uses_new_column')
        self.assertEqual(uses_new['status'], 'Different')
        uses_new_ddl = uses_new['diff_ddl']
        self.assertLess(uses_new_ddl.index('ADD COLUMN x'),
                        uses_new_ddl.index('(a + x)'), uses_new_ddl)
        self.execute_sql(self.tar_database, uses_new_ddl)

        response_data = self.compare()
        for title in ('gen_expr_changed', 'gen_uses_new_column'):
            changed = self.find_object(response_data, title)
            self.assertEqual(changed['status'], 'Identical',
                             changed.get('diff_ddl'))

        # The rows already in the target are recomputed with the new
        # expressions.
        for title, value in (('gen_expr_changed', 10),
                             ('gen_uses_new_column', 6)):
            rows = self.execute_sql(
                self.tar_database,
                'SELECT b FROM {0}.{1}'.format(SCHEMA_NAME, title),
                fetch=True)
            self.assertEqual(rows, [(value,)])

    def tearDown(self):
        """This function drops the added databases"""
        super().tearDown()
        for db_name in (self.src_database, self.tar_database):
            connection = utils.get_db_connection(self.server['db'],
                                                 self.server['username'],
                                                 self.server['db_password'],
                                                 self.server['host'],
                                                 self.server['port'],
                                                 self.server['sslmode'])
            try:
                utils.drop_database(connection, db_name)
            finally:
                connection.close()
