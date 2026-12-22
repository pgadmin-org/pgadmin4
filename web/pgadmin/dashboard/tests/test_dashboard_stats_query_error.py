##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Regression test: when the statistics query fails, dashboard_stats()
returns the error to the browser instead of raising a TypeError by
reading rows out of the error message (#10973)."""

import inspect
import json
from unittest.mock import MagicMock, patch

from flask import g

from pgadmin.dashboard import dashboard_stats
from pgadmin.utils.route import BaseTestGenerator

ERROR = 'another command is already in progress'


class DashboardStatsQueryErrorTest(BaseTestGenerator):

    scenarios = [
        ('dashboard_stats reports a failed statistics query', dict()),
    ]

    def runTest(self):
        # Skip the login and connection preconditions, which need a
        # connected server; the view body is what is under test.
        view = inspect.unwrap(dashboard_stats)

        with self.app.test_request_context(
                '/dashboard/dashboard_stats/1/1?chart_names=session_stats'), \
                patch('pgadmin.dashboard.render_template',
                      return_value='SELECT 1'):
            g.conn = MagicMock()
            g.conn.execute_dict.return_value = (False, ERROR)
            g.template_path = 'dashboard/sql/#160000#'

            response = view(sid=1, did=1)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(json.loads(response.data)['errormsg'], ERROR)
