##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json

from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils
from . import utils as debugger_utils
from unittest.mock import patch
from regression import parent_node_dict
from pgadmin.browser.server_groups.servers.databases.schemas.functions \
    .tests import utils as funcs_utils
from pgadmin.browser.server_groups.servers.databases.tests import \
    utils as db_utils


class DebuggerSelectFrame(BaseTestGenerator):
    """ This class will select a frame from the call stack whilst debugging."""

    scenarios = utils.generate_scenarios('select_frame',
                                         debugger_utils.test_cases)

    def setUp(self):
        super().setUp()
        self.schema_data = parent_node_dict['schema'][-1]
        self.server_id = self.schema_data['server_id']
        self.db_id = self.schema_data['db_id']
        self.schema_id = self.schema_data['schema_id']

        funcs_utils.set_up(self)

        self.test_data['funcowner'] = self.server["username"]

        function_info = debugger_utils.create_function(self, utils)

        self.func_id = json.loads(function_info.data)['node']['_id']

        if self.add_extension:
            debugger_utils.add_extension(self, utils, db_utils=db_utils)

        init_debugger = debugger_utils.init_debugger_function(self)

        self.trans_id = json.loads(init_debugger.data)['data']['trans_id']

        if self.init_target:
            debugger_utils.initialize_target(self, utils)
            debugger_utils.start_listener(self, utils, db_utils)
            self.port_no = debugger_utils.messages(self, utils, db_utils)
            debugger_utils.start_execution(self, utils, db_utils)

    def send_request(self):
        return self.tester.get(
            self.url + str(self.trans_id) + '/' + str(self.frame_id),
            content_type='application/json')

    def runTest(self):
        if self.mocking_required:
            with patch(self.mock_data["function_name"],
                       return_value=eval(self.mock_data["return_value"])):
                response = self.send_request()
        else:
            response = self.send_request()

        self.assertEqual(response.status_code,
                         self.expected_data['status_code'])

        data = json.loads(response.data)['data']
        self.assertEqual(data['status'], self.expected_data['status'])
        if 'result' in self.expected_data:
            self.assertEqual(data['result'], self.expected_data['result'])
        if self.is_positive_test:
            # Frame 0 is the function being debugged, so its source is
            # returned.
            self.assertIn('v_count', data['result'][0]['src'])

    def tearDown(self):
        if self.init_target:
            debugger_utils.abort_debugger(self)
        debugger_utils.close_debugger(self)
        debugger_utils.delete_function(self, utils)
        db_utils.disconnect_database(self, self.server_id, self.db_id)
