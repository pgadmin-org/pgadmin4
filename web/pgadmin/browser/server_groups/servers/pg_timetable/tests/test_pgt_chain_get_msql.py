##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################
from unittest.mock import patch

import json
import uuid
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils
from . import utils as pgt_utils


class PgtChainGetMsqlTestCase(BaseTestGenerator):
    """This class will test the msql for pgTimetable chain API"""
    scenarios = utils.generate_scenarios("pgt_chain_msql",
                                         pgt_utils.test_cases)

    def setUp(self):
        super().setUp()
        flag, msg = pgt_utils.is_valid_server_to_run_pgtimetable(self)
        if not flag:
            self.skipTest(msg)
        flag, msg = pgt_utils.is_pgtimetable_installed_on_server(self)
        if not flag:
            self.skipTest(msg)

        self.data = self.test_data

        name = "test_chain_msql%s" % str(uuid.uuid4())[1:8]
        self.chain_id = pgt_utils.create_pgtimetable_chain(self, name)

    def runTest(self):
        """This function will get msql for pgTimetable chain"""

        if self.is_positive_test:
            url_encode_data = self.data

            response = pgt_utils.api_get_msql(self, url_encode_data)

            utils.assert_status_code(self, response)

            # urlencode() turns a Python bool into "False"/"True", which the
            # endpoint cannot JSON-decode; scenarios send "false" so the
            # preview renders the disabled state correctly.
            if self.data.get('live') == 'false':
                self.assertIn('live = false', response.json['data'])

            if ('ctasks' in self.data and
                    pgt_utils.pgtimetable_task_live_column_exists(self)):
                self.assertIn('live = false', response.json['data'])

    def tearDown(self):
        """Clean up code"""
        pgt_utils.delete_pgtimetable_chain(self)
