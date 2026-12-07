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

from unittest.mock import MagicMock, patch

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
            include_create_database=True, dns_owner=True,
            dns_privilege=True, dns_comments=True, list=True)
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
        for opt in self.not_expected + ['--list']:
            self.assertNotIn(opt, args)
        conninfo = conninfo_to_dict(args[args.index('--dbname') + 1])
        self.assertEqual(conninfo['dbname'], self.dbname)


class AdjustOptionsJobCountTestCase(BaseTestGenerator):
    """A job count sent as a number reaches the utility as text, so the
    job description can be built after the target is dropped."""

    scenarios = [
        ('Integer', dict(jobs=2, expected='2')),
        ('Text', dict(jobs='3', expected='3')),
        ('Absent', dict(jobs=None, expected=None)),
    ]

    def runTest(self):
        data = dict(format='custom', database='t', no_of_jobs=self.jobs)
        adjusted = nd.adjust_options(data, nd.PATH_PRECREATE, 'postgres')
        self.assertEqual(adjusted['no_of_jobs'], self.expected)
        manager = MagicMock(version=170000, use_ssh_tunnel=0,
                            user='postgres')
        server = MagicMock(host='localhost', port=5432, username='postgres')
        with self.app.app_context():
            args = get_restore_util_args(
                adjusted, manager, server, MagicMock(), MagicMock(), 'f')
        self.assertTrue(all(isinstance(a, str) for a in args))


class CheckOptionsTestCase(BaseTestGenerator):
    """Options pg_restore would reject, or that restore no schema into the
    new database, are refused before anything runs."""

    scenarios = [
        ('Two jobs on a tar archive', dict(
            archive_format='TAR', options=dict(no_of_jobs=2),
            refused='tar')),
        ('Two jobs on a tar archive under its own name', dict(
            path=nd.PATH_CREATE, archive_format='TAR',
            options=dict(no_of_jobs='2'), refused='tar')),
        ('One job on a tar archive', dict(
            archive_format='TAR', options=dict(no_of_jobs=1),
            emitted=['--jobs'])),
        ('Four jobs on a custom archive', dict(
            options=dict(no_of_jobs=4), emitted=['--jobs'])),
        ('Four jobs on a directory', dict(
            archive_format='DIRECTORY', options=dict(no_of_jobs='4'),
            emitted=['--jobs'])),
        ('No jobs given', dict(options=dict(no_of_jobs=''))),
        ('Jobs that are not a whole number', dict(
            options=dict(no_of_jobs='two'), refused='whole number')),
        ('Zero jobs', dict(options=dict(no_of_jobs=0),
                           refused='whole number')),
        ('65 jobs where pgAdmin runs on Windows', dict(
            platform='win32', options=dict(no_of_jobs=65),
            refused='64')),
        ('64 jobs where pgAdmin runs on Windows', dict(
            platform='win32', options=dict(no_of_jobs='64'),
            emitted=['--jobs'])),
        ('More jobs than pg_restore accepts elsewhere', dict(
            platform='linux', options=dict(no_of_jobs=2147483648),
            refused='2147483647')),
        ('65 jobs elsewhere', dict(
            platform='darwin', options=dict(no_of_jobs=65),
            emitted=['--jobs'])),
        ('Jobs with a single transaction under a new name', dict(
            options=dict(no_of_jobs=2, single_transaction=True),
            refused='Single transaction')),
        ('Jobs with a single transaction under its own name: stripped', dict(
            path=nd.PATH_CREATE,
            options=dict(no_of_jobs=2, single_transaction=True),
            emitted=['--jobs', '--create'],
            not_emitted=['--single-transaction'])),
        ('Data section alone', dict(
            options=dict(data=True), refused='Pre-data')),
        ('Post-data section alone', dict(
            options=dict(post_data=True), refused='Pre-data')),
        ('Data and post-data under its own name', dict(
            path=nd.PATH_CREATE, options=dict(data=True, post_data=True),
            refused='Pre-data')),
        ('Pre-data and data', dict(
            options=dict(pre_data=True, data=True),
            emitted=['--section=pre-data', '--section=data'])),
        ('Only statistics on PostgreSQL 18', dict(
            version=180000, options=dict(only_statistics=True),
            refused='Only statistics')),
        ('Only statistics is not sent before PostgreSQL 18', dict(
            options=dict(only_statistics=True),
            not_emitted=['--statistics-only'])),
        ('Do not save Schema on PostgreSQL 18', dict(
            version=180000, options=dict(no_schema=True),
            refused='Schema')),
        ('Do not save Data is allowed', dict(
            version=180000, options=dict(no_data=True),
            emitted=['--no-data'])),
    ]

    def runTest(self):
        with patch.object(nd.sys, 'platform',
                          getattr(self, 'platform', 'linux')):
            self._run()

    def _run(self):
        version = getattr(self, 'version', 170000)
        data = dict(format='custom', database='target_db', **self.options)
        adjusted = nd.adjust_options(
            data, getattr(self, 'path', nd.PATH_PRECREATE), 'postgres')

        with self.app.test_request_context():
            if hasattr(self, 'refused'):
                with self.assertRaises(nd.Refusal) as ctx:
                    nd.check_options(
                        adjusted, getattr(self, 'archive_format', 'CUSTOM'),
                        version)
                self.assertEqual(ctx.exception.reason, 'options')
                self.assertEqual(ctx.exception.status, 400)
                self.assertIn(self.refused, ctx.exception.message)
                return
            nd.check_options(
                adjusted, getattr(self, 'archive_format', 'CUSTOM'), version)
            args = get_restore_util_args(
                adjusted, MagicMock(version=version, use_ssh_tunnel=0),
                MagicMock(host='localhost', port=5432, username='postgres'),
                MagicMock(), MagicMock(), 'f')

        for opt in getattr(self, 'emitted', []):
            self.assertIn(opt, args)
        for opt in getattr(self, 'not_emitted', []):
            self.assertNotIn(opt, args)
