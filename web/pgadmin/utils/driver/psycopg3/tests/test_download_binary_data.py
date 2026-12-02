##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""``download_binary_data()`` must return the requested cell and leave the
cursor where it found it, including when every row has already been read
(pgAdmin issue #10906). psycopg will not scroll a client-side cursor to the
position one past the last row, which is where a fully read result sits."""

from unittest.mock import MagicMock

from pgadmin.utils.driver.psycopg3.connection import Connection
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils

SQL = "SELECT ('\\x0' || i)::bytea AS b FROM generate_series(1, 3) i"


class DownloadBinaryDataTest(BaseTestGenerator):

    scenarios = [
        ('Download with no rows read yet', dict(rows_read=0)),
        ('Download with some rows read', dict(rows_read=1)),
        ('Download with every row read', dict(rows_read=3)),
    ]

    def setUp(self):
        self.pg_conn = test_utils.get_db_connection(
            self.server['db'],
            self.server['username'],
            self.server['db_password'],
            self.server['host'],
            self.server['port'],
            self.server['sslmode']
        )

    def runTest(self):
        conn = Connection(MagicMock(sid=1), 'test-conn-id', 'testdb')
        cur = self.pg_conn.cursor()
        cur.execute(SQL)
        for _ in range(self.rows_read):
            cur.fetchone()

        for row_pos in range(3):
            with self.app.test_request_context():
                value = conn.download_binary_data(
                    cur, {'rowpos': row_pos, 'colpos': 0})
            self.assertEqual(bytes(value), bytes([row_pos + 1]))
            self.assertEqual(cur.rownumber, self.rows_read)

        # The next fetch carries on from where it left off.
        self.assertEqual(len(cur.fetchall()), 3 - self.rows_read)

    def tearDown(self):
        self.pg_conn.close()
