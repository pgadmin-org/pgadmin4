##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json
from urllib.parse import urlencode

from pgadmin.browser.server_groups.servers.databases.schemas.tests import \
    utils as schema_utils
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils


class SequenceMsqlTestCase(BaseTestGenerator):
    """This class will check the modified SQL of a new sequence."""
    scenarios = [
        ('Fetch msql of a new sequence',
         dict(url='/browser/sequence/msql/',
              data={'name': 'test_sequence_msql'},
              expected_status_code=200,
              expected_message=None)),
        ('Fetch msql of a new sequence without a name',
         dict(url='/browser/sequence/msql/',
              data={},
              expected_status_code=400,
              expected_message='Could not find the required parameter '
                               '(name).')),
    ]

    def setUp(self):
        super().setUp()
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
        schema_response = schema_utils.verify_schemas(self.server,
                                                      self.db_name,
                                                      self.schema_name)
        if not schema_response:
            raise Exception("Could not find the schema.")

    def runTest(self):
        """This function will fetch the msql of a new sequence."""
        data = dict(self.data)
        if 'name' in data:
            data['schema'] = self.schema_name
        response = self.tester.get(
            self.url + str(utils.SERVER_GROUP) + '/' +
            str(self.server_id) + '/' +
            str(self.db_id) + '/' +
            str(self.schema_id) + '/?' +
            urlencode({k: json.dumps(v) for k, v in data.items()}),
            follow_redirects=True)
        self.assertEqual(response.status_code, self.expected_status_code)
        if self.expected_message:
            self.assertEqual(response.json['errormsg'],
                             self.expected_message)

    def tearDown(self):
        # Disconnect the database
        database_utils.disconnect_database(self, self.server_id, self.db_id)
