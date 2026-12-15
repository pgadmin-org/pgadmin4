##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The table, index and database Statistics tabs show the counters that
PostgreSQL 18 and 19 added to the pg_stat_* views, and only on servers
new enough to have them."""

import json
import uuid

from pgadmin.browser.server_groups.servers.databases.schemas.tables. \
    indexes.tests import utils as indexes_utils
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils
from . import utils as tables_utils


PG18_TABLE_COLUMNS = [
    'Total vacuum time (ms)',
    'Total autovacuum time (ms)',
    'Total analyze time (ms)',
    'Total autoanalyze time (ms)',
]
PG18_DATABASE_COLUMNS = [
    'Parallel workers to launch',
    'Parallel workers launched',
]
PG19_COLUMNS = ['Statistics reset']


class StatsNewerColumnsTestCase(BaseTestGenerator):
    """Fetch the Statistics tab of a table, an index and a database and
    check which version-specific columns come back."""

    scenarios = [
        ('Table statistics', dict(
            node='table',
            by_version={180000: PG18_TABLE_COLUMNS,
                        190000: PG19_COLUMNS})),
        ('Index statistics', dict(
            node='index',
            by_version={190000: PG19_COLUMNS})),
        ('Database statistics', dict(
            node='database',
            by_version={180000: PG18_DATABASE_COLUMNS})),
    ]

    def setUp(self):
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
        suffix = str(uuid.uuid4())[1:8]
        if self.node in ('table', 'index'):
            self.table_name = "test_stats_cols_%s" % suffix
            self.table_id = tables_utils.create_table(
                self.server, self.db_name, self.schema_name, self.table_name)
        if self.node == 'index':
            self.index_id = indexes_utils.create_index(
                self.server, self.db_name, self.schema_name,
                self.table_name, "test_stats_cols_idx_%s" % suffix, "name")

    def _url(self):
        base = [utils.SERVER_GROUP, self.server_id, self.db_id]
        if self.node == 'database':
            return '/browser/database/stats/{0}/{1}/{2}'.format(*base)
        if self.node == 'table':
            return '/browser/table/stats/{0}/{1}/{2}/{3}/{4}'.format(
                *base, self.schema_id, self.table_id)
        return '/browser/index/stats/{0}/{1}/{2}/{3}/{4}/{5}'.format(
            *base, self.schema_id, self.table_id, self.index_id)

    def runTest(self):
        response = self.tester.get(self._url(), follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))['data']
        columns = [col['name'] for col in data['columns']]

        version = self.server_information['server_version']
        for min_version, expected in self.by_version.items():
            for name in expected:
                if version >= min_version:
                    self.assertIn(name, columns)
                else:
                    self.assertNotIn(name, columns)

    def tearDown(self):
        database_utils.disconnect_database(self, self.server_id, self.db_id)
