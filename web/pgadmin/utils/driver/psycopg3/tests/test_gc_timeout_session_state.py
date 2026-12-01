##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Regression test for #10917: releasing an idle session's connections in
gc_timeout() must not change the saved connection state in the Flask
session of the request that runs the sweep."""

import datetime
from unittest.mock import MagicMock, patch

from flask import session

from config import PG_DEFAULT_DRIVER
from pgadmin.utils.driver import get_driver
import pgadmin.utils.driver.psycopg3 as psycopg3_driver
from pgadmin.utils.driver.psycopg3.server_manager import ServerManager
from pgadmin.utils.route import BaseTestGenerator


class GcTimeoutKeepsCurrentSessionStateTest(BaseTestGenerator):
    """gc_timeout() releases the idle session's manager without touching
    the current session's saved state for the same server id."""

    scenarios = [
        ('Current session has saved state for the same server',
         dict(saved={1: {'sid': 1, 'ver': 'saved'}})),
        ('Current session has no saved state',
         dict(saved=None)),
    ]

    def runTest(self):
        idle_mgr = ServerManager.__new__(ServerManager)
        idle_mgr.sid = 1
        idle_mgr.connections = {'CONN:1': MagicMock(conn_id='CONN:1')}
        idle_mgr.connections['CONN:1'].connected.return_value = False

        managers = {
            'idle': {'pinged': datetime.datetime.now() -
                     datetime.timedelta(days=1),
                     '1': idle_mgr},
        }

        with self.app.test_request_context():
            if self.saved is not None:
                session['__pgsql_server_managers'] = dict(self.saved)
            driver = get_driver(PG_DEFAULT_DRIVER)
            with patch.object(driver, 'managers', managers), \
                    patch.object(psycopg3_driver, 'session',
                                 MagicMock(sid='current')), \
                    patch.object(driver, 'run_session_gc_callbacks'), \
                    patch.object(ServerManager, 'stop_ssh_tunnel'):
                driver.gc_timeout()

            self.assertEqual(session.get('__pgsql_server_managers'),
                             self.saved)
            self.assertEqual(idle_mgr.connections, {})
            self.assertFalse(
                getattr(idle_mgr, 'releasing_for_other_session', False))
