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
from unittest.mock import patch

from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.driver.psycopg3.connection import Connection
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils
from . import utils as subscription_utils


class SubscriptionUpdateRefreshTestCase(BaseTestGenerator):
    """Check that REFRESH PUBLICATION is run on its own, after the rest of
    the update, as PostgreSQL refuses to run it in a transaction block."""

    url = '/browser/subscription/obj/'
    scenarios = [
        ('Refresh publication with other changes', dict(
            test_data={'port': '5444', 'pub': ['test_pub'],
                       'refresh_pub': True,
                       'copy_data_after_refresh': True},
            other_sql=['port=5444', 'SET PUBLICATION test_pub '
                       'WITH (refresh = false)'],
            refresh_sql='REFRESH PUBLICATION WITH (copy_data = true)',
        )),
        ('Refresh publication after a rename', dict(
            test_data={'rename': True, 'refresh_pub': True},
            other_sql=['RENAME TO'],
            refresh_sql='REFRESH PUBLICATION WITH (copy_data = false)',
        )),
        ('Refresh publication fails after the rest is saved', dict(
            test_data={'port': '5444', 'refresh_pub': True},
            other_sql=['port=5444'],
            refresh_sql='REFRESH PUBLICATION WITH (copy_data = false)',
            refresh_error='could not connect to the publisher',
        )),
    ]

    def setUp(self):
        super().setUp()
        self.db_name = parent_node_dict["database"][-1]["db_name"]
        schema_info = parent_node_dict["schema"][-1]
        self.server_id = schema_info["server_id"]
        self.db_id = schema_info["db_id"]
        if schema_info["server_version"] < 99999:
            self.skipTest("Logical replication is not supported "
                          "for server version less than 10")
        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.server_id, self.db_id)
        if not db_con['data']["connected"]:
            raise Exception("Could not connect to database.")

        self.subscription_name = "test_subscription_refresh_%s" % (
            str(uuid.uuid4())[1:8])
        self.subscription_id = subscription_utils.create_subscription(
            self.server, self.db_name, self.subscription_name)

    def runTest(self):
        data = dict(self.test_data, id=self.subscription_id)
        data.pop('rename', None)
        if self.test_data.get('rename'):
            self.original_name = self.subscription_name
            self.subscription_name = "test_subscription_refresh_2_%s" % (
                str(uuid.uuid4())[1:8])
        data['name'] = self.subscription_name

        executed = []
        real_execute_dict = Connection.execute_dict

        # The test subscription is disabled and has no publisher, so
        # PostgreSQL would reject the refresh itself; record it instead.
        def execute_dict(conn, query, *args, **kwargs):
            executed.append(query)
            if 'REFRESH PUBLICATION' in query:
                if hasattr(self, 'refresh_error'):
                    return False, self.refresh_error
                return True, {'rows': []}
            return real_execute_dict(conn, query, *args, **kwargs)

        with patch.object(Connection, 'execute_dict', autospec=True,
                          side_effect=execute_dict):
            response = self.tester.put(
                '{0}{1}/{2}/{3}/{4}'.format(
                    self.url, utils.SERVER_GROUP, self.server_id,
                    self.db_id, self.subscription_id),
                data=json.dumps(data), follow_redirects=True)

        if hasattr(self, 'refresh_error'):
            self.assertEqual(response.status_code, 500)
            errormsg = json.loads(response.data.decode())['errormsg']
            self.assertIn('other changes were saved', errormsg)
            self.assertIn(self.refresh_error, errormsg)
        else:
            self.assertEqual(response.status_code, 200)

        refresh = [q for q in executed if 'REFRESH PUBLICATION' in q]
        self.assertEqual(len(refresh), 1)
        # The refresh is a statement of its own, using the new name, and
        # runs after everything else in the update.
        self.assertEqual(
            ' '.join(refresh[0].split()),
            'ALTER SUBSCRIPTION {0} {1};'.format(self.subscription_name,
                                                 self.refresh_sql))
        self.assertEqual(executed[-1], refresh[0])
        update = executed[-2]
        for sql in self.other_sql:
            self.assertIn(sql, ' '.join(update.split()))

    def tearDown(self):
        # Drop the original name too, in case the rename did not happen.
        for name in {self.subscription_name,
                     getattr(self, 'original_name', self.subscription_name)}:
            subscription_utils.delete_subscription(self.server, self.db_name,
                                                   name)
        database_utils.disconnect_database(self, self.server_id, self.db_id)
