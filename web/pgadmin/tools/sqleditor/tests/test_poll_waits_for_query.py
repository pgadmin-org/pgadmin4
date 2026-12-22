##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A poll request waits briefly for a running query before it answers
'Busy', so that the browser does not poll hundreds of times a second."""

import json
import secrets
import threading
import time
from unittest.mock import MagicMock, patch

import pgadmin.tools.sqleditor as sqleditor
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.tools.sqleditor.utils.start_running_query import QueryThread
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils


class PollWaitsForQueryTest(BaseTestGenerator):
    """'Busy' is answered only after the wait, a result without delay."""

    def setUp(self):
        database_info = parent_node_dict["database"][-1]
        self.server_id = database_info["server_id"]
        self.db_id = database_info["db_id"]
        db_con = database_utils.connect_database(
            self, utils.SERVER_GROUP, self.server_id, self.db_id)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to the database.")
        self.trans_id = str(secrets.choice(range(1, 9999999)))
        response = self.tester.post(
            '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'.format(
                self.trans_id, utils.SERVER_GROUP, self.server_id,
                self.db_id),
            data=json.dumps({"dbname": database_info["db_name"]}))
        self.assertEqual(response.status_code, 200)

    def tearDown(self):
        self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        database_utils.disconnect_database(self, self.server_id, self.db_id)

    def runTest(self):
        # A wait longer than the query shows that the answer comes when the
        # query ends, and not when the wait does.
        with patch.object(sqleditor, 'POLL_WAIT', 30):
            start = time.monotonic()
            self._start('SELECT pg_sleep(1)')
            self.assertEqual(self._poll(), 'Success')
            self.assertLess(time.monotonic() - start, 15)

        # Stand in for the query's thread, so that it runs for as long as
        # needed however slow the test is.
        self._start('SELECT 1')
        stop = threading.Event()
        with self.app.app_context():
            thread = QueryThread(target=stop.wait)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(stop.set)
        find_thread = sqleditor._get_query_thread
        with patch.object(sqleditor, '_get_query_thread',
                          side_effect=lambda trans_obj: thread
                          if thread.is_alive() else find_thread(trans_obj)):
            start = time.monotonic()
            self.assertEqual(self._poll(), 'Busy')
            self.assertGreaterEqual(time.monotonic() - start,
                                    sqleditor.POLL_WAIT / 2)
            stop.set()
            thread.join()
            with patch.object(sqleditor, 'POLL_WAIT', 30):
                self.assertEqual(self._poll(), 'Success')

    def _start(self, sql):
        response = self.tester.post(
            '/sqleditor/query_tool/start/{0}'.format(self.trans_id),
            data=json.dumps({"sql": sql}), content_type='html/json')
        self.assertEqual(response.status_code, 200)

    def _poll(self):
        response = self.tester.get(
            '/sqleditor/poll/{0}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)
        return json.loads(response.data.decode('utf-8'))['data']['status']


class GetQueryThreadTest(BaseTestGenerator):
    """Only a running query thread counts as a running query."""

    scenarios = [
        ('A running query thread is found', dict(
            query_thread=True, finished=False, found=True)),
        ('A finished query thread is not found', dict(
            query_thread=True, finished=True, found=False)),
        ('Another thread given the same id is not found', dict(
            query_thread=False, finished=False, found=False)),
    ]

    def runTest(self):
        stop = threading.Event()
        with self.app.app_context():
            thread_class = QueryThread if self.query_thread \
                else threading.Thread
            thread = thread_class(target=stop.wait)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(stop.set)
        trans_obj = MagicMock()
        trans_obj.get_thread_native_id.return_value = thread.native_id
        if self.finished:
            stop.set()
            thread.join()

        self.assertIs(sqleditor._get_query_thread(trans_obj),
                      thread if self.found else None)
