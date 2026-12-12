##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The debugger opens its connections under prefixed UUID4 ids, so they
cannot match a connection another tool holds (issue #11048)."""

import uuid
from unittest.mock import patch, MagicMock

import pgadmin.tools.debugger as debugger
from pgadmin.utils.route import BaseTestGenerator


class TestDebuggerConnectionIds(BaseTestGenerator):
    """Each endpoint that opens a debugger connection asks the connection
    manager for a new prefixed UUID4 id every time."""

    scenarios = [
        ('Debugger connection opened by initialize_target', dict(
            method='post',
            url='/debugger/initialize_target/direct/1/1/1/1/1',
            prefix=debugger._CONN_ID_PREFIX,
        )),
        ('Target connection opened by start_execution', dict(
            method='get',
            url='/debugger/start_execution/1/5432',
            prefix=debugger._EXE_CONN_ID_PREFIX,
        )),
    ]

    def runTest(self):
        conn = MagicMock()
        # Stop the endpoint straight after it asks for the connection.
        conn.connect.return_value = (False, 'not connecting in this test')
        manager = MagicMock()
        manager.connection.return_value = conn
        driver = MagicMock()
        driver.connection_manager.return_value = manager
        instance = MagicMock(
            debugger_data={'server_id': 1, 'database_id': 1})

        with patch.object(debugger, 'get_driver', return_value=driver), \
                patch.object(debugger, 'DebuggerInstance',
                             return_value=instance):
            for _ in range(2):
                response = getattr(self.tester, self.method)(self.url)
                self.assertEqual(response.status_code, 500)

        conn_ids = [c.kwargs['conn_id']
                    for c in manager.connection.call_args_list]
        self.assertEqual(len(conn_ids), 2)
        self.assertNotEqual(conn_ids[0], conn_ids[1])
        for conn_id in conn_ids:
            self.assertTrue(conn_id.startswith(self.prefix), conn_id)
            self.assertEqual(
                uuid.UUID(hex=conn_id[len(self.prefix):]).version, 4)
