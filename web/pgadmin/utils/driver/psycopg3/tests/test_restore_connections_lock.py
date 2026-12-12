##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Unit tests for reconnecting a server's connections in
Driver.connection_manager() and ServerManager._restore_connections().

When a server can no longer be reached (for example after switching
VPN), each request for it tries to reconnect and waits for the
connection timeout. That must neither hold up requests for other
servers nor fail when another request adds or releases a connection
meanwhile (issue #10935).

Run as plain unittest TestCases without a Postgres server connection.
"""

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils.driver.psycopg3 import Driver
from pgadmin.utils.driver.psycopg3.server_manager import ServerManager

MODULE = 'pgadmin.utils.driver.psycopg3'

# How long to wait for another thread to reach a point before failing,
# rather than hang the suite. A passing run never waits for it.
DEADLINE = 30


class _PureUnitTestSetupMixin:
    """setUp here calls unittest.TestCase.setUp directly, skipping
    BaseTestGenerator.setUp's Postgres connection."""

    def setUp(self):
        unittest.TestCase.setUp(self)


def make_manager(sid):
    """A ServerManager built without a Server row."""
    manager = ServerManager.__new__(ServerManager)
    manager.sid = sid
    manager.connections = {}
    manager.shared = False
    manager.passexec = None
    manager.use_ssh_tunnel = 0
    manager.update_session = MagicMock()
    return manager


class TestRestoreConnectionsWhileConnectionsChange(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A connection added by another request whilst a reconnect waits on
    the network does not make _restore_connections() fail with
    'dictionary changed size during iteration'."""

    scenarios = [('default', dict())]

    def runTest(self):
        manager = make_manager(1)

        def connect():
            # Another request opens a connection (as
            # ServerManager.connection() does) meanwhile.
            manager.connections['CONN:2'] = MagicMock(wasConnected=False)

        manager.connections['DB:postgres'] = MagicMock(
            wasConnected=True, auto_reconnect=True,
            **{'connect.side_effect': connect})

        manager._restore_connections()

        manager.connections['DB:postgres'].connect.assert_called_once_with()
        self.assertIn('CONN:2', manager.connections)


class TestReconnectDoesNotBlockOtherServers(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Whilst one server's connections are being reconnected, a request
    for another server still gets its manager."""

    scenarios = [('default', dict())]

    def runTest(self):
        unreachable = make_manager(1)
        other = make_manager(2)
        reconnecting = threading.Event()
        give_up = threading.Event()

        def slow_reconnect():
            # Stands in for connect() waiting for the connection timeout
            # of a server that cannot be reached.
            reconnecting.set()
            give_up.wait(DEADLINE)

        unreachable._restore_connections = slow_reconnect
        other._restore_connections = MagicMock()

        driver = Driver()
        session = SimpleNamespace(sid='test-session-10935')
        driver.managers[session.sid] = {'1': unreachable, '2': other}
        server = MagicMock()
        server.query.filter_by.side_effect = lambda id: MagicMock(**{
            'first.return_value': SimpleNamespace(id=id, shared=False)})

        results = {}

        def request(sid):
            results[sid] = driver.connection_manager(sid)

        with patch(MODULE + '.config.SERVER_MODE', False), \
                patch(MODULE + '.session', session), \
                patch(MODULE + '.Server', server), \
                patch.object(Driver, '_current_pga_user',
                             return_value=None), \
                patch.object(Driver, '_manager_is_stale',
                             return_value=False), \
                patch(MODULE + '.passexec_details_changed',
                      return_value=False):
            first = threading.Thread(target=request, args=(1,))
            first.start()
            try:
                self.assertTrue(reconnecting.wait(DEADLINE))

                second = threading.Thread(target=request, args=(2,))
                second.start()
                second.join(DEADLINE)
                self.assertFalse(second.is_alive(),
                                 'the request for the other server waited '
                                 'for the reconnect')
                # Otherwise the second request may only have returned
                # because the reconnect gave up after DEADLINE.
                self.assertTrue(first.is_alive(),
                                'the reconnect finished before the request '
                                'for the other server returned')
                self.assertIs(results[2], other)
                other._restore_connections.assert_called_once_with()
            finally:
                give_up.set()
                first.join(DEADLINE)

        self.assertIs(results[1], unreachable)
