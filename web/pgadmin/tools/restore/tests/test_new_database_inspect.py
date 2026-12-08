##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Unit tests for reading the database name out of a backup."""

import os
import subprocess
import tempfile
from unittest.mock import patch, MagicMock

from pgadmin.tools.restore.new_database import (
    ARCHIVE, PLAIN, ArchiveInspectionError, Refusal, check_plain_file,
    parse_list_format, parse_list_output, inspect_archive)
from pgadmin.utils.route import BaseTestGenerator

HEADER = ';\n; Archive created at 2026-12-03 13:48:35 EST\n'
TOC = '217; 1259 16385 TABLE public t postgres\n'


class ParseListOutputTestCase(BaseTestGenerator):
    """The database name is read from the header comments only."""

    scenarios = [
        ('Plain name', dict(
            text=HEADER + ';     dbname: app_prod\n' + ';\n' + TOC,
            expected='app_prod')),
        ('Name with a space', dict(
            text=';     dbname: My DB\n', expected='My DB')),
        ('Non-ASCII name', dict(
            text=';     dbname: naïve\n', expected='naïve')),
        ('Windows line endings', dict(
            text=';\r\n;     dbname: app_prod\r\n;\r\n',
            expected='app_prod')),
        ('No dbname line', dict(
            text=HEADER + ';\n' + TOC, expected=None)),
        ('dbname text in the TOC is ignored', dict(
            text=(HEADER + ';\n' + TOC + '; dbname: not_this\n' +
                  '218; 1259 1 TABLE public dbname: other postgres\n'),
            expected=None)),
    ]

    def runTest(self):
        self.assertEqual(parse_list_output(self.text), self.expected)


def _completed(returncode, stdout='', stderr=''):
    return MagicMock(returncode=returncode, stdout=stdout, stderr=stderr)


class InspectArchiveTestCase(BaseTestGenerator):
    """pg_restore --list decides archive versus plain SQL."""

    scenarios = [
        ('Archive', dict(
            result=_completed(
                0, HEADER + ';     dbname: app_prod\n;     Format: TAR\n;\n'),
            expected=(ARCHIVE, 'app_prod', 'TAR'), error=None)),
        ('Plain SQL file', dict(
            result=_completed(
                1, stderr='pg_restore: error: input file appears to be a '
                          'text format dump. Please use psql.\n'),
            expected=(PLAIN, None, None), error=None)),
        ('Other failure', dict(
            result=_completed(1, stderr='pg_restore: error: bad file\n'),
            expected=None, error='bad file')),
        ('Timeout', dict(
            result=subprocess.TimeoutExpired('pg_restore', 10),
            expected=None, error='')),
    ]

    def runTest(self):
        with patch('pgadmin.tools.restore.new_database.subprocess.run') \
                as run:
            if isinstance(self.result, Exception):
                run.side_effect = self.result
            else:
                run.return_value = self.result
            if self.error is None:
                self.assertEqual(
                    inspect_archive('pg_restore', '/f'), self.expected)
            else:
                with self.assertRaises(ArchiveInspectionError) as ctx:
                    inspect_archive('pg_restore', '/f')
                self.assertIn(self.error, str(ctx.exception))


class InspectForcesCLocaleTestCase(BaseTestGenerator):
    """Plain detection matches English text, so the locale is pinned."""

    scenarios = [('Call arguments', dict())]

    def runTest(self):
        with patch('pgadmin.tools.restore.new_database.subprocess.run') \
                as run:
            run.return_value = _completed(0, ';     dbname: x\n')
            inspect_archive('pg_restore', '/dev/fd/5', pass_fds=(5,))
        args, kwargs = run.call_args
        self.assertEqual(args[0], ['pg_restore', '--list', '/dev/fd/5'])
        self.assertEqual(kwargs['env']['LC_ALL'], 'C')
        self.assertEqual(kwargs['pass_fds'], (5,))


class InspectNonUtf8ListingTestCase(BaseTestGenerator):
    """A listing with LATIN1 object names is still read, and a database
    name that is not UTF-8 is not offered as the target."""

    scenarios = [
        ('LATIN1 table name', dict(
            header=b'app', table=b'caf\\351', dbname='app')),
        ('LATIN1 database name', dict(
            header=b'caf\\351', table=b't', dbname=None)),
    ]

    def runTest(self):
        if os.name == 'nt':
            self.skipTest('Uses a shell script as pg_restore.')
        tmp = tempfile.mkdtemp()
        script = os.path.join(tmp, 'pg_restore')
        with open(script, 'wb') as f:
            f.write(b"#!/bin/sh\nprintf ';     dbname: " + self.header +
                    b"\\n;     Format: CUSTOM\\n;\\n217; 1259 1 TABLE "
                    b"public " + self.table + b" postgres\\n'\n")
        os.chmod(script, 0o755)
        try:
            self.assertEqual(inspect_archive(script, '/f'),
                             (ARCHIVE, self.dbname, 'CUSTOM'))
        finally:
            os.remove(script)
            os.rmdir(tmp)


class ParseListFormatTestCase(BaseTestGenerator):
    """The archive format is read from the header comments only."""

    scenarios = [
        ('Custom', dict(
            text=HEADER + ';     Format: CUSTOM\n;\n' + TOC,
            expected='CUSTOM')),
        ('Tar', dict(text=';     Format: TAR\r\n', expected='TAR')),
        ('No Format line', dict(text=HEADER + ';\n' + TOC, expected=None)),
    ]

    def runTest(self):
        self.assertEqual(parse_list_format(self.text), self.expected)


FIXTURES = os.path.join(os.path.dirname(__file__), 'plain_fixtures')


class CheckPlainFileTestCase(BaseTestGenerator):
    """A plain file that creates, drops or connects to a database is
    refused, whether read through a descriptor or by name."""

    scenarios = [
        ('pg_dump -C', dict(fixture='create.sql', refused=True)),
        ('pg_dump -C -c', dict(fixture='create_clean.sql', refused=True)),
        ('pg_dumpall', dict(fixture='dumpall.sql', refused=True)),
        ('An ordinary plain dump', dict(fixture='plain.sql', refused=False)),
    ]

    def runTest(self):
        path = os.path.join(FIXTURES, self.fixture)
        fd = os.open(path, os.O_RDONLY)
        try:
            # Windows has no os.pread, and never hands over a descriptor.
            cases = [(path, None)]
            if hasattr(os, 'pread'):
                cases.insert(0, ('/dev/fd/{0}'.format(fd), fd))
            for utility_file, use_fd in cases:
                with self.app.test_request_context():
                    if self.refused:
                        with self.assertRaises(Refusal) as ctx:
                            check_plain_file(utility_file, use_fd)
                        self.assertEqual(ctx.exception.reason,
                                         'plain_database')
                        self.assertEqual(ctx.exception.status, 400)
                        self.assertNotIn(FIXTURES, ctx.exception.message)
                    else:
                        self.assertIsNone(
                            check_plain_file(utility_file, use_fd))
            # The restore reads the same descriptor from the start.
            self.assertEqual(os.lseek(fd, 0, os.SEEK_CUR), 0)
        finally:
            os.close(fd)


class CheckPlainFileWindowsFlagsTestCase(BaseTestGenerator):
    """On Windows a file read by name is opened without os.O_NONBLOCK,
    which it lacks, and with os.O_BINARY, so that a Ctrl-Z byte does not
    end the scan early."""

    scenarios = [('Windows open flags', dict())]

    def runTest(self):
        saved = {name: getattr(os, name)
                 for name in ('O_NONBLOCK', 'O_BINARY') if hasattr(os, name)}
        real_open = os.open
        flags = []

        def fake_open(path, flag, *args):
            flags.append(flag)
            return real_open(path, os.O_RDONLY)

        if 'O_NONBLOCK' in saved:
            del os.O_NONBLOCK
        os.O_BINARY = 0x8000
        try:
            with self.app.test_request_context(), \
                    patch('os.open', side_effect=fake_open):
                self.assertIsNone(check_plain_file(
                    os.path.join(FIXTURES, 'plain.sql'), None))
        finally:
            del os.O_BINARY
            for name, value in saved.items():
                setattr(os, name, value)
        self.assertEqual(flags, [os.O_RDONLY | 0x8000])


class CheckPlainFileUnreadableTestCase(BaseTestGenerator):
    """A file that cannot be opened by name is refused without its path."""

    scenarios = [('Missing file', dict())]

    def runTest(self):
        missing = os.path.join(tempfile.mkdtemp(), 'gone.sql')
        with self.app.test_request_context(), \
                self.assertRaises(Refusal) as ctx:
            check_plain_file(missing, None)
        self.assertEqual(ctx.exception.reason, 'unreadable')
        self.assertNotIn(missing, ctx.exception.message)
        os.rmdir(os.path.dirname(missing))
