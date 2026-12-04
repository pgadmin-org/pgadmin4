##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Unit tests for the psql version check made before a plain restore.

A psql that still expands backquotes in the argument of \\unrestrict lets
the plain-format file it restores run a shell command, despite the
\\restrict that pgAdmin starts the restore with. In server mode that would
be a command run as the pgAdmin service account, so use_sql_utility() must
refuse such a psql; in desktop mode it is left to the user.
"""

import subprocess
from unittest.mock import MagicMock, patch

from pgadmin.tools.restore import use_sql_utility
from pgadmin.utils.route import BaseTestGenerator

PSQL = '/usr/local/pgsql-test/psql'


class RestorePsqlVersionTestCase(BaseTestGenerator):
    """Only a psql with the \\unrestrict fix may restore in server mode."""

    scenarios = [
        ('psql 13.23 is refused in server mode', dict(
            version='psql (PostgreSQL) 13.23', server_mode=True,
            allowed=False)),
        ('psql 12 is refused in server mode', dict(
            version='psql (PostgreSQL) 12.22', server_mode=True,
            allowed=False)),
        ('psql 14.23 is refused in server mode', dict(
            version='psql (PostgreSQL) 14.23', server_mode=True,
            allowed=False)),
        ('psql 14.24 is allowed in server mode', dict(
            version='psql (PostgreSQL) 14.24', server_mode=True,
            allowed=True)),
        ('psql 15.18 is refused in server mode', dict(
            version='psql (PostgreSQL) 15.18', server_mode=True,
            allowed=False)),
        ('psql 15.19 is allowed in server mode', dict(
            version='psql (PostgreSQL) 15.19', server_mode=True,
            allowed=True)),
        ('psql 16.14 is refused in server mode', dict(
            version='psql (PostgreSQL) 16.14', server_mode=True,
            allowed=False)),
        ('psql 16.15 is allowed in server mode', dict(
            version='psql (PostgreSQL) 16.15', server_mode=True,
            allowed=True)),
        ('psql 17.10 is refused in server mode', dict(
            version='psql (PostgreSQL) 17.10', server_mode=True,
            allowed=False)),
        ('psql 17.11 is allowed in server mode', dict(
            version='psql (PostgreSQL) 17.11', server_mode=True,
            allowed=True)),
        ('psql 18.4 is refused in server mode', dict(
            version='psql (PostgreSQL) 18.4', server_mode=True,
            allowed=False)),
        ('A packaged psql 18.6 is allowed in server mode', dict(
            version='psql (PostgreSQL) 18.6 (Debian 18.6-1.pgdg13+2)',
            server_mode=True, allowed=True)),
        ('A psql 18 release candidate is refused in server mode', dict(
            version='psql (PostgreSQL) 18rc1', server_mode=True,
            allowed=False)),
        ('A psql 19 development build is refused in server mode', dict(
            version='psql (PostgreSQL) 19devel', server_mode=True,
            allowed=False)),
        ('A psql 19 beta is refused in server mode', dict(
            version='psql (PostgreSQL) 19beta1', server_mode=True,
            allowed=False)),
        ('A psql 19 release candidate is refused in server mode', dict(
            version='psql (PostgreSQL) 19rc1', server_mode=True,
            allowed=False)),
        ('psql 19.0 is allowed in server mode', dict(
            version='psql (PostgreSQL) 19.0', server_mode=True,
            allowed=True)),
        ('Unrecognised version output is refused in server mode', dict(
            version='not psql', server_mode=True, allowed=False)),
        ('A psql that fails to run is refused in server mode', dict(
            version=OSError('exec format error'), server_mode=True,
            allowed=False)),
        ('A psql that exits non-zero is refused in server mode', dict(
            version='psql (PostgreSQL) 18.6', server_mode=True,
            allowed=False, returncode=1)),
        # EDB Postgres Advanced Server's banner has a third version
        # component ('psql (EnterpriseDB) MAJOR.MINOR.BUILD'); the regex
        # only captures MAJOR and MINOR, which is pinned here as the
        # current, conservative behaviour. Whether an EPAS MINOR tracks
        # the same \unrestrict fix cadence as upstream PostgreSQL's is
        # not confirmed; this documents refusing it, not endorses it as
        # correct for every EPAS release.
        ('An EnterpriseDB psql banner below the fixed minor is refused '
         'in server mode', dict(
             version='psql (EnterpriseDB) 18.1.0', server_mode=True,
             allowed=False)),
        ('psql 13.23 is left to the user in desktop mode', dict(
            version='psql (PostgreSQL) 13.23', server_mode=False,
            allowed=True)),
    ]

    @patch('pgadmin.tools.restore.does_utility_exist', return_value=None)
    @patch('pgadmin.tools.restore.subprocess.run')
    def runTest(self, run_mock, _exists_mock):
        if isinstance(self.version, Exception):
            run_mock.side_effect = self.version
        else:
            run_mock.return_value = subprocess.CompletedProcess(
                [PSQL, '--version'],
                getattr(self, 'returncode', 0),
                stdout=self.version + '\n', stderr='')

        manager = MagicMock()
        manager.utility.return_value = PSQL
        manager.use_ssh_tunnel = False
        server = MagicMock(host='192.0.2.1', port=5432,
                           username='test_user')

        with patch('pgadmin.tools.restore.config.SERVER_MODE',
                   self.server_mode), \
                patch('pgadmin.tools.restore.utility_connection_params',
                      return_value={}), \
                patch('pgadmin.tools.restore.utility_conninfo',
                      return_value='dbname=test_db'):
            error, utility, args = use_sql_utility(
                {'database': 'test_db'}, manager, server, '/test/file.sql')

        if self.allowed:
            self.assertIsNone(error)
            self.assertEqual(utility, PSQL)
            self.assertIn('--file', args)
        else:
            self.assertIn('cannot be restored', error)
            self.assertIsNone(utility)
            self.assertIsNone(args)
