##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json
import uuid

from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils
from . import utils as subscription_utils


class SubscriptionStatsTestCase(BaseTestGenerator):
    """Check the Statistics tab of a subscription, including the error and
    conflict counters from pg_stat_subscription_stats."""

    scenarios = [
        ('Statistics of a single subscription', dict(single=True)),
        ('Statistics of all subscriptions', dict(single=False)),
    ]

    def setUp(self):
        super().setUp()
        self.db_name = parent_node_dict["database"][-1]["db_name"]
        schema_info = parent_node_dict["schema"][-1]
        self.server_id = schema_info["server_id"]
        self.db_id = schema_info["db_id"]
        self.server_version = schema_info["server_version"]
        if self.server_version < 150000:
            self.skipTest("pg_stat_subscription_stats is not available "
                          "before PostgreSQL 15")
        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.server_id, self.db_id)
        if not db_con['data']["connected"]:
            raise Exception("Could not connect to database.")

        self.subscription_name = "test_subscription_stats_%s" % (
            str(uuid.uuid4())[1:8])
        self.subscription_id = subscription_utils.create_subscription(
            self.server, self.db_name, self.subscription_name)

    def runTest(self):
        url = '/browser/subscription/stats/{0}/{1}/{2}/'.format(
            utils.SERVER_GROUP, self.server_id, self.db_id)
        if self.single:
            url += str(self.subscription_id)
        response = self.tester.get(url)
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))['data']

        # A disabled subscription has no workers, but it must still be
        # listed exactly once so that its counters are shown.
        rows = [row for row in data['rows']
                if row['Subscription name'] ==
                self.subscription_name]
        self.assertEqual(len(rows), 1)
        self.assertEqual(str(rows[0]['Apply errors']), '0')

        columns = [col['name'] for col in data['columns']]
        self.assertIn('Apply errors', columns)
        if self.server_version >= 190000:
            self.assertIn('Table sync errors', columns)
            self.assertIn('Sequence sync errors', columns)
            self.assertIn('Update conflicts (deleted)', columns)
        else:
            self.assertIn('Sync errors', columns)
        if self.server_version >= 180000:
            self.assertIn('Insert conflicts (exists)', columns)
            self.assertIn('Multiple unique conflicts', columns)

    def tearDown(self):
        subscription_utils.delete_subscription(self.server, self.db_name,
                                               self.subscription_name)
        database_utils.disconnect_database(self, self.server_id, self.db_id)
