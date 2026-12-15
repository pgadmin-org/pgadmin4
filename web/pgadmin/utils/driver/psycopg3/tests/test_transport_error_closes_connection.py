##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Regression tests: a query that fails because the socket to the server
failed must close the connection, even when libpq has not marked it as
bad, so the blocking execute functions reconnect (or report the
connection as lost) rather than reusing it.

Some socket errors, such as EADDRNOTAVAIL after a network change, leave
libpq reporting the connection as open whilst it still waits for the
failed query's result, so every later query on it failed with "another
command is already in progress" and the Dashboard kept polling a dead
connection for hours (#10973)."""

from unittest.mock import MagicMock, patch

import psycopg

from pgadmin.utils.driver.psycopg3.connection import Connection
from pgadmin.utils.exception import ConnectionLost
from pgadmin.utils.route import BaseTestGenerator

TRANSPORT_ERROR = ("consuming input failed: could not receive data from "
                   "server: Can't assign requested address")
SQL_ERROR = 'relation "no_such_table" does not exist'


class TransportErrorClosesConnectionTest(BaseTestGenerator):

    scenarios = [
        ('A transport error with auto-reconnect reconnects and re-runs '
         'the query',
         dict(error=TRANSPORT_ERROR, auto_reconnect=True,
              connect_status=True, expect_closed=True,
              expected='rows')),
        ('A transport error with a failed reconnect reports the '
         'connection as lost',
         dict(error=TRANSPORT_ERROR, auto_reconnect=True,
              connect_status=False, expect_closed=True,
              expected='lost')),
        ('A transport error without auto-reconnect reports the '
         'connection as lost',
         dict(error=TRANSPORT_ERROR, auto_reconnect=False,
              connect_status=None, expect_closed=True,
              expected='lost')),
        ('An ordinary SQL error leaves the connection open and is '
         'returned to the caller',
         dict(error=SQL_ERROR, auto_reconnect=True,
              connect_status=None, expect_closed=False,
              expected='error')),
        ('A server error whose text looks like a transport error leaves '
         'the connection open and is returned to the caller',
         dict(error=TRANSPORT_ERROR, sqlstate='P0001', auto_reconnect=True,
              connect_status=None, expect_closed=False,
              expected='error')),
    ]
    sqlstate = None

    def runTest(self):
        manager = MagicMock(sid=1)
        conn = Connection(manager, 'DB:testdb', 'testdb',
                          auto_reconnect=self.auto_reconnect)
        conn.python_encoding = 'utf-8'
        conn.wasConnected = True

        pg_conn = MagicMock()
        pg_conn.closed = False
        pg_conn.info.user = 'postgres'
        pg_conn.info.host = 'localhost'
        pg_conn.info.dbname = 'testdb'

        def close():
            pg_conn.closed = True
        pg_conn.close.side_effect = close
        conn.conn = pg_conn

        cur = MagicMock()
        # The first attempt fails; a retry after reconnecting succeeds.
        error_cls = psycopg.errors.lookup(self.sqlstate) \
            if self.sqlstate else psycopg.OperationalError
        cur.execute.side_effect = [error_cls(self.error), None]
        cur.description = None
        cur.nextset.return_value = None
        cur.get_rowcount.return_value = 1
        cur.fetchall.return_value = [{'x': 1}]

        def connect(**kwargs):
            if self.connect_status:
                conn.conn = pg_conn
                pg_conn.closed = False
            return self.connect_status, None

        with self.app.test_request_context(), \
                patch('pgadmin.utils.driver.psycopg3.connection.'
                      'current_user', MagicMock(email='test@example.com')), \
                patch.object(conn, '_Connection__cursor',
                             return_value=(True, cur)), \
                patch.object(conn, 'connect',
                             side_effect=connect) as mock_connect:
            if self.expected == 'lost':
                with self.assertRaises(ConnectionLost):
                    conn.execute_dict('SELECT 1')
                status = result = None
            else:
                status, result = conn.execute_dict('SELECT 1')

        if self.expect_closed:
            pg_conn.close.assert_called_once()
        else:
            pg_conn.close.assert_not_called()
            self.assertIs(conn.conn, pg_conn)

        if self.expected == 'rows':
            mock_connect.assert_called_once()
            self.assertTrue(status)
            self.assertEqual(result['rows'], [{'x': 1}])
        elif self.expected == 'error':
            mock_connect.assert_not_called()
            self.assertFalse(status)
            self.assertIn(self.error, result)
        elif self.auto_reconnect:
            mock_connect.assert_called_once()
        else:
            mock_connect.assert_not_called()
