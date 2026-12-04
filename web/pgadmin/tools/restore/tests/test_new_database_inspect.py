##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Unit tests for reading the database name out of a backup."""

import subprocess
from unittest.mock import patch, MagicMock

from pgadmin.tools.restore.new_database import (
    ARCHIVE, PLAIN, ArchiveInspectionError, parse_list_output,
    inspect_archive)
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
            result=_completed(0, HEADER + ';     dbname: app_prod\n;\n'),
            expected=(ARCHIVE, 'app_prod'), error=None)),
        ('Plain SQL file', dict(
            result=_completed(
                1, stderr='pg_restore: error: input file appears to be a '
                          'text format dump. Please use psql.\n'),
            expected=(PLAIN, None), error=None)),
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
