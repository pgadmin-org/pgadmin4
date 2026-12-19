##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Regression tests for pinning completed Query Tool results."""

import secrets
from unittest.mock import patch

from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.tools.sqleditor.tests.execute_query_test_utils import \
    execute_query
from pgadmin.tools.sqleditor.utils import pinned_results
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils


class TestPinnedResults(BaseTestGenerator):
    """Use the real query, poll, pin and paging routes."""

    scenarios = [
        ('Pinned results survive later queries', dict()),
    ]

    def runTest(self):
        """Check result identity, quotas, page boundaries and cleanup."""
        sid = self.server_id
        name = 'pins_' + secrets.token_hex(4)
        did = test_utils.create_database(self.server, name)
        self.addCleanup(self.drop_database, name)
        database_utils.connect_database(self, test_utils.SERVER_GROUP,
                                        sid, did)
        trans = secrets.randbelow(9999999) + 1
        url = '/sqleditor/initialize/sqleditor/{}/{}/{}/{}'.format(
            trans, test_utils.SERVER_GROUP, sid, did)
        self.assertEqual(self.tester.post(
            url, json={'dbname': name}).status_code, 200)
        self.addCleanup(self.tester.delete,
                        '/sqleditor/close/{}'.format(trans))

        def execute(sql):
            ok, response = execute_query(
                self.tester, sql, '/sqleditor/query_tool/start/{}'.format(
                    trans), '/sqleditor/poll/{}'.format(trans))
            self.assertTrue(ok)
            return response['data']

        def pin_url(result):
            return '/sqleditor/pin_result/{}/{}'.format(
                trans, result['result_id'])

        def fetch(result, first, last):
            return self.tester.get('/sqleditor/fetch_window/{}/{}/{}'.format(
                trans, first, last), query_string={'pin': result['result_id']})

        first = execute("SELECT i, NULL, 'é' FROM generate_series(1,4001) i")
        with patch.object(pinned_results, 'MAX_RESULT_BYTES', 1024):
            self.assertEqual(self.tester.post(pin_url(first)).status_code, 400)
        self.assertEqual(self.tester.post(pin_url(first)).status_code, 200)
        self.assertEqual(self.tester.post(pin_url(first)).status_code, 200)
        second = execute("SELECT 'other'")
        self.assertEqual(self.tester.post(pin_url(first)).status_code, 400)
        for limit in ('MAX_PINS', 'MAX_USER_BYTES', 'MAX_WORKER_BYTES'):
            with self.subTest(limit=limit), patch.object(
                    pinned_results, limit, 1):
                self.assertEqual(
                    self.tester.post(pin_url(second)).status_code, 400)
        with patch('pgadmin.tools.sqleditor._pin_owner',
                   return_value=(0, 'another-session', trans)):
            self.assertEqual(fetch(first, 1, 1).status_code, 400)
            self.tester.delete(pin_url(first))
        self.assertEqual(self.tester.post(pin_url(second)).status_code, 200)
        execute("SELECT 42")
        last = fetch(first, 4001, 6000).get_json()['data']
        self.assertEqual(last['result'], [[4001, None, 'é']])
        self.assertEqual(last['pagination']['page_no'], 3)
        self.assertEqual(last['pagination']['rows_to'], 4001)
        self.assertEqual(fetch(first, 1, 1).get_json()['data']['result'],
                         first['result'][:1])
        self.assertEqual(fetch(first, 2, 1).status_code, 400)
        self.assertEqual(self.tester.delete(pin_url(first)).status_code, 200)
        self.assertEqual(fetch(first, 1, 1).status_code, 400)
        self.assertEqual(fetch(second, 1, 1).get_json()['data']['result'],
                         [['other']])
        live = self.tester.get('/sqleditor/fetch_window/{}/1/1'.format(trans))
        self.assertEqual(live.get_json()['data']['result'], [[42]])

        empty = execute('SELECT 1 WHERE FALSE')
        self.assertEqual(self.tester.post(pin_url(empty)).status_code, 200)
        self.assertEqual(fetch(empty, 1, 1).get_json()['data']['result'], [])

    def drop_database(self, name):
        """Remove the temporary database after closing its Query Tool."""
        conn = test_utils.get_db_connection(
            self.server['db'], self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'], self.server['sslmode'])
        test_utils.drop_database(conn, name)
