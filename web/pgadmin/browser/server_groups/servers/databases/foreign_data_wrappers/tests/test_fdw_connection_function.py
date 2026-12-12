##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json
import re

from flask import render_template

from pgadmin.browser.server_groups.servers.databases.tests import \
    utils as database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

TEMPLATE_PATH = 'foreign_data_wrappers/sql/#190000#/'


def _flatten(sql):
    return re.sub(r'\s+', ' ', sql).strip()


class FDWConnectionFunctionTemplatesTestCase(BaseTestGenerator):
    """Render the PostgreSQL 19 foreign data wrapper templates that handle
    the connection function; they do not need a PostgreSQL 19 server."""

    scenarios = [
        ('Create with a connection function', dict(
            template='create.sql',
            data={'name': 'test_fdw', 'fdwhan': 'public.test_handler',
                  'fdwconn': 'public.test_connection'},
            expected=['CREATE FOREIGN DATA WRAPPER test_fdw HANDLER '
                      'public.test_handler CONNECTION '
                      'public.test_connection;'],
            not_expected=[],
        )),
        ('Create without a connection function', dict(
            template='create.sql',
            data={'name': 'test_fdw'},
            expected=['CREATE FOREIGN DATA WRAPPER test_fdw;'],
            not_expected=['CONNECTION'],
        )),
        ('Set the connection function', dict(
            template='update.sql',
            data={'name': 'test_fdw', 'fdwconn': 'public.test_connection'},
            o_data={'name': 'test_fdw', 'fdwconn': None},
            expected=['ALTER FOREIGN DATA WRAPPER test_fdw CONNECTION '
                      'public.test_connection;'],
            not_expected=['NO CONNECTION'],
        )),
        ('Remove the connection function', dict(
            template='update.sql',
            data={'name': 'test_fdw', 'fdwconn': None},
            o_data={'name': 'test_fdw', 'fdwconn': 'public.test_connection'},
            expected=['ALTER FOREIGN DATA WRAPPER test_fdw NO CONNECTION;'],
            not_expected=[],
        )),
        ('Leave the connection function alone', dict(
            template='update.sql',
            data={'name': 'test_fdw', 'description': 'test'},
            o_data={'name': 'test_fdw', 'fdwconn': 'public.test_connection'},
            expected=['COMMENT ON FOREIGN DATA WRAPPER test_fdw'],
            not_expected=['CONNECTION'],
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
        if hasattr(self, 'o_data'):
            kwargs['o_data'] = self.o_data
        with self.app.app_context():
            sql = _flatten(render_template(TEMPLATE_PATH + self.template,
                                           **kwargs))
        for expected in self.expected:
            self.assertIn(expected, sql)
        for not_expected in self.not_expected:
            self.assertNotIn(not_expected, sql)

    def tearDown(self):
        self.conn.close()


class FDWGetConnectionsTestCase(BaseTestGenerator):
    """Fetch the functions that can be used as a foreign data wrapper
    connection function."""

    scenarios = [('Get the connection functions', dict())]

    def setUp(self):
        super().setUp()
        schema_data = parent_node_dict['schema'][-1]
        self.server_id = schema_data['server_id']
        self.db_id = schema_data['db_id']
        self.server_version = schema_data['server_version']

    def runTest(self):
        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.server_id, self.db_id)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to database.")

        response = self.tester.get(
            '/browser/foreign_data_wrapper/get_connections/{0}/{1}/{2}/'
            .format(utils.SERVER_GROUP, self.server_id, self.db_id),
            content_type='html/json')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))['data']
        self.assertIsInstance(data, list)
        if self.server_version < 190000:
            self.assertEqual(data, [])

    def tearDown(self):
        database_utils.disconnect_database(self, self.server_id, self.db_id)
