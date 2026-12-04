##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for choosing how to restore into a new database, and for the
options that cannot apply on each path."""

from unittest.mock import MagicMock

from psycopg.conninfo import conninfo_to_dict

from pgadmin.tools.restore import get_restore_util_args
from pgadmin.tools.restore import new_database as nd
from pgadmin.utils.route import BaseTestGenerator


class ChoosePathTestCase(BaseTestGenerator):
    """The archive's own database name decides between the paths."""

    scenarios = [
        ('Archive of the target creates it', dict(
            fmt=nd.ARCHIVE, dbname='a', target='a', expected=nd.PATH_CREATE)),
        ('Archive of another database precreates', dict(
            fmt=nd.ARCHIVE, dbname='a', target='b',
            expected=nd.PATH_PRECREATE)),
        ('Archive without a name precreates', dict(
            fmt=nd.ARCHIVE, dbname=None, target='a',
            expected=nd.PATH_PRECREATE)),
        ('Plain file precreates', dict(
            fmt=nd.PLAIN, dbname=None, target='a',
            expected=nd.PATH_PRECREATE)),
        ('Name comparison is exact', dict(
            fmt=nd.ARCHIVE, dbname='A', target='a',
            expected=nd.PATH_PRECREATE)),
    ]

    def runTest(self):
        self.assertEqual(
            nd.choose_path(self.fmt, self.dbname, self.target),
            self.expected)


class AdjustOptionsTestCase(BaseTestGenerator):
    """adjust_options feeds get_restore_util_args on each path."""

    scenarios = [
        ('Create path', dict(
            path=nd.PATH_CREATE, dbname='postgres',
            expected=['--create', '--no-owner', '--no-privileges',
                      '--no-comments'],
            not_expected=['--clean', '--if-exists', '--single-transaction',
                          '--data-only'])),
        ('Precreate path', dict(
            path=nd.PATH_PRECREATE, dbname='target_db',
            expected=['--single-transaction', '--no-owner',
                      '--no-privileges', '--no-comments'],
            not_expected=['--create', '--clean', '--if-exists',
                          '--data-only'])),
    ]

    def runTest(self):
        data = dict(
            format='custom', database='target_db', clean=True,
            if_exists=True, single_transaction=True, only_data=True,
            include_create_database=False, dns_owner=True,
            dns_privilege=True, dns_comments=True)
        original = dict(data)

        adjusted = nd.adjust_options(data, self.path, 'postgres')
        self.assertEqual(data, original)
        self.assertEqual(adjusted['target_database'], 'target_db')

        manager = MagicMock(version=170000, use_ssh_tunnel=0)
        server = MagicMock(host='localhost', port=5432, username='postgres')
        with self.app.app_context():
            args = get_restore_util_args(
                adjusted, manager, server, MagicMock(), MagicMock(), 'f')

        for opt in self.expected:
            self.assertIn(opt, args)
        for opt in self.not_expected:
            self.assertNotIn(opt, args)
        conninfo = conninfo_to_dict(args[args.index('--dbname') + 1])
        self.assertEqual(conninfo['dbname'], self.dbname)
