##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Regression tests for #10890: releasing connections frees the result of
the last asynchronous query, one failing connection does not stop the rest
of a server's connections being released, and cancelling another pgAdmin
user's query does not decrypt their saved password with the wrong key."""

from unittest.mock import MagicMock, patch

from pgadmin.utils.driver.psycopg3 import connection as connection_module
from pgadmin.utils.driver.psycopg3 import \
    server_manager as server_manager_module
from pgadmin.utils.driver.psycopg3.connection import Connection
from pgadmin.utils.driver.psycopg3.server_manager import ServerManager
from pgadmin.utils.route import BaseTestGenerator


class ReleaseDropsAsyncCursorTest(BaseTestGenerator):
    """Connection._release() closes and drops the async cursor."""

    scenarios = [
        ('The cursor is dropped with the connection',
         dict(was_connected=True, close_error=None)),
        ('The cursor is dropped when the connection was already gone',
         dict(was_connected=False, close_error=None)),
        ('The cursor is dropped when closing the connection fails',
         dict(was_connected=True, close_error=OSError('gone'))),
    ]

    def runTest(self):
        conn = Connection(MagicMock(sid=1), 'CONN:1', 'testdb', async_=0)
        pg_conn = MagicMock()
        if self.close_error:
            pg_conn.close.side_effect = self.close_error
        conn.conn = pg_conn if self.was_connected else None
        conn.wasConnected = self.was_connected
        cur = MagicMock(closed=False)
        conn._Connection__async_cursor = cur

        with patch.object(connection_module, 'current_app', MagicMock()):
            if self.close_error:
                with self.assertRaises(OSError):
                    conn._release()
            else:
                conn._release()

        cur.close_cursor.assert_called_once_with()
        self.assertIsNone(conn._Connection__async_cursor)


class ReleaseContinuesAfterFailureTest(BaseTestGenerator):
    """ServerManager.release() releases every connection even when
    cancelling or closing one of them raises."""

    scenarios = [
        ('Cancelling a transaction fails', dict(fail='cancel_transaction')),
        ('Closing a connection fails', dict(fail='_release')),
    ]

    def runTest(self):
        manager = ServerManager.__new__(ServerManager)
        conns = {}
        for i in range(3):
            c = MagicMock(conn_id='CONN:{0}'.format(i))
            c.connected.return_value = True
            conns[c.conn_id] = c
        getattr(conns['CONN:0'], self.fail).side_effect = \
            UnicodeDecodeError('utf-8', b'\xcb', 0, 1, 'bad')
        manager.connections = dict(conns)

        with patch.object(server_manager_module, 'current_app',
                          MagicMock()), \
                patch.object(ServerManager, 'stop_ssh_tunnel'), \
                patch.object(ServerManager, 'update_session'):
            self.assertTrue(manager.release())

        for c in conns.values():
            c._release.assert_called_once_with()
        self.assertEqual(manager.connections, {})
        self.assertIsNone(manager.password)


class CancelOtherUsersTransactionTest(BaseTestGenerator):
    """cancel_transaction() decrypts the saved password only with the key
    of the pgAdmin user the connection belongs to."""

    scenarios = [
        ('Own connection', dict(owner='me', decrypted=True)),
        ('Another user\'s connection', dict(owner='other', decrypted=False)),
    ]

    def runTest(self):
        # A password server: a token method cancels with libpq's cancel
        # request instead, and never decrypts a password.
        manager = MagicMock(sid=1, password='enc', kerberos_conn=False,
                            pga_user=self.owner, user='postgres',
                            auth_method='password')
        conn = Connection(manager, 'CONN:1', 'testdb', async_=1)
        conn._Connection__backend_pid = 42
        manager.connection.return_value = conn

        user = MagicMock()
        user.query.filter_by.return_value.first.return_value = object()
        decrypt = MagicMock(return_value=b'secret')
        with patch.object(connection_module, 'User', user), \
                patch.object(connection_module, 'current_user',
                             MagicMock(fs_uniquifier='me')), \
                patch.object(connection_module, 'current_app',
                             MagicMock()), \
                patch.object(connection_module, 'get_crypt_key',
                             MagicMock(return_value=(True, 'key'))), \
                patch.object(connection_module, 'decrypt', decrypt), \
                patch.object(connection_module, 'ConnectionLocker',
                             MagicMock()), \
                patch.object(connection_module.psycopg, 'connect',
                             MagicMock()):
            status, _ = conn.cancel_transaction('1')

        self.assertTrue(status)
        self.assertEqual(decrypt.called, self.decrypted)
        manager.create_connection_string.assert_called_once_with(
            'testdb', 'postgres', 'secret' if self.decrypted else None)
