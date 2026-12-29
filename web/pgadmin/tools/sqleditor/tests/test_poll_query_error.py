##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""poll() must report a failed query with HTTP 200 and success set to 0
rather than as an HTTP 500 (#10615).

The poll request is valid and is handled correctly when PostgreSQL rejects
the query, so nothing in pgAdmin has failed. Some corporate proxies replace
the body of 5xx responses, which hid the PostgreSQL error from the Query
Tool. A lost connection must still be reported as a 503 so that the Query
Tool offers to reconnect."""

import json
import secrets
from unittest.mock import MagicMock, patch

from pgadmin.utils.route import BaseTestGenerator


class TestPollQueryError(BaseTestGenerator):
    """Check the response poll() returns when the query fails."""

    scenarios = [
        ('Query error is returned with HTTP 200 and success 0', dict(
            connected=True,
            messages=[],
            expected_status=200,
            expected_errormsg='ERROR:  syntax error at or near "SELEC"',
        )),
        ('Query error keeps the notices raised before it', dict(
            connected=True,
            messages=['NOTICE:  before the error\n'],
            expected_status=200,
            expected_errormsg='NOTICE:  before the error\n\n'
                              '******* Error *******\n\n'
                              'ERROR:  syntax error at or near "SELEC"',
        )),
        ('Lost connection is still returned with HTTP 503', dict(
            connected=False,
            messages=[],
            expected_status=503,
            expected_errormsg='Connection to the server has been lost.',
        )),
    ]

    def runTest(self):
        trans_id = secrets.choice(range(1, 9999999))

        async_cursor = MagicMock()
        async_cursor._query = None

        conn = MagicMock()
        conn.poll.return_value = (
            False, 'ERROR:  syntax error at or near "SELEC"')
        conn.connected.return_value = self.connected
        conn.messages.return_value = self.messages
        conn.transaction_status.return_value = 3
        conn._Connection__async_cursor = async_cursor

        trans_obj = MagicMock()
        trans_obj.get_thread_native_id.return_value = None

        with patch(
            'pgadmin.tools.sqleditor.check_transaction_status',
            return_value=(True, None, conn, trans_obj, {})
        ):
            response = self.tester.get(
                '/sqleditor/poll/{0}'.format(trans_id))

        self.assertEqual(response.status_code, self.expected_status)

        response_data = json.loads(response.data.decode('utf-8'))
        self.assertEqual(response_data['success'], 0)
        self.assertEqual(response_data['errormsg'], self.expected_errormsg)

        if self.connected:
            self.assertEqual(
                response_data['data']['transaction_status'], 3)
            self.assertEqual(
                response_data['data']['explain_query_length'], 0)
        else:
            self.assertEqual(response_data['info'], 'CONNECTION_LOST')
