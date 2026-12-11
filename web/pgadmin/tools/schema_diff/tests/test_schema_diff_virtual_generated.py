##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Schema Diff tests for virtual generated columns.

On PostgreSQL 18 a generated column is virtual unless it is declared STORED.
Schema Diff has to recreate such a column as a virtual generated column,
rather than as an ordinary column with a DEFAULT or as a stored generated
column, and applying the SQL it generates has to leave the two tables
identical (#11034).
"""

import json
import secrets
import uuid

from pgadmin.utils.route import BaseSocketTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

SCHEMA_NAME = 'test_virtual_generated_diff'

SOURCE_DDL = """
CREATE SCHEMA {0};

CREATE TABLE {0}.gen_identical (
    a integer,
    b integer GENERATED ALWAYS AS (a * 2) VIRTUAL
);

CREATE TABLE {0}.gen_source_only (
    a integer,
    b integer GENERATED ALWAYS AS (a * 2) STORED,
    c integer GENERATED ALWAYS AS (a * 3) VIRTUAL
);

CREATE TABLE {0}.gen_column_added (
    a integer,
    b integer GENERATED ALWAYS AS (a * 2) VIRTUAL
);
"""

TARGET_DDL = """
CREATE SCHEMA {0};

CREATE TABLE {0}.gen_identical (
    a integer,
    b integer GENERATED ALWAYS AS (a * 2) VIRTUAL
);

CREATE TABLE {0}.gen_column_added (a integer);
"""


class SchemaDiffVirtualGeneratedTestCase(BaseSocketTestGenerator):
    """ This class tests Schema Diff against virtual generated columns. """
    scenarios = [
        ('Schema diff comparison of virtual generated columns', dict())
    ]
    SOCKET_NAMESPACE = '/schema_diff'

    def setUp(self):
        super().setUp()

        # Generated columns can only be virtual from PostgreSQL 18.
        connection = utils.get_db_connection(self.server['db'],
                                             self.server['username'],
                                             self.server['db_password'],
                                             self.server['host'],
                                             self.server['port'],
                                             self.server['sslmode'])
        pg_cursor = connection.cursor()
        pg_cursor.execute("SHOW server_version_num")
        server_version = int(pg_cursor.fetchone()[0])
        connection.close()
        if server_version < 180000:
            self.skipTest(
                "Virtual generated columns not supported below PG 18")

        self.src_database = "db_vgen_diff_src_%s" % str(uuid.uuid4())[1:8]
        self.tar_database = "db_vgen_diff_tar_%s" % str(uuid.uuid4())[1:8]

        self.src_db_id = utils.create_database(self.server, self.src_database)
        self.tar_db_id = utils.create_database(self.server, self.tar_database)

        self.server = parent_node_dict["server"][-1]["server"]
        self.server_id = parent_node_dict["server"][-1]["server_id"]

        self.execute_sql(self.src_database, SOURCE_DDL.format(SCHEMA_NAME))
        self.execute_sql(self.tar_database, TARGET_DDL.format(SCHEMA_NAME))

    def execute_sql(self, db_name, sql):
        """
        Run a statement batch against one of the test databases.

        :param db_name: Database to run against
        :param sql: SQL to execute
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
        utils.set_isolation_level(connection, old_isolation_level)
        connection.commit()
        connection.close()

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
        """ This function will test Schema Diff for virtual generated columns.
        """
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

        # Each difference is applied to the target. A virtual generated
        # column recreated as an ordinary column with a DEFAULT, or as a
        # stored generated column, leaves a difference behind.
        expected = {
            'gen_source_only': (
                'Source Only',
                ('b integer GENERATED ALWAYS AS ((a * 2)) STORED',
                 'c integer GENERATED ALWAYS AS ((a * 3)) VIRTUAL')),
            'gen_column_added': (
                'Different',
                ('ADD COLUMN b integer GENERATED ALWAYS AS ((a * 2)) '
                 'VIRTUAL',)),
        }
        for title, (status, statements) in expected.items():
            compared = self.find_object(response_data, title)
            self.assertEqual(compared['status'], status, title)
            for statement in statements:
                self.assertIn(statement, compared['diff_ddl'], title)
            self.assertNotIn(' DEFAULT ', compared['diff_ddl'], title)
            self.execute_sql(self.tar_database, compared['diff_ddl'])

        response_data = self.compare()
        for title in expected:
            compared = self.find_object(response_data, title)
            self.assertEqual(compared['status'], 'Identical',
                             '{0}: {1}'.format(title,
                                               compared.get('diff_ddl')))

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
            utils.drop_database(connection, db_name)
