##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A utility reaching a server through an SSH tunnel must be given the
database host name as its host, with the tunnel's local port, and reach the
local end of the tunnel through hostaddr, as the interactive connection
does. Given the tunnel's address as its host instead, libpq checks the
server certificate against 127.0.0.1, and sslmode=verify-full fails.
"""

from unittest.mock import MagicMock, patch

from pgadmin.misc.bgprocess.processes import BatchProcess
from pgadmin.tools.backup import _get_args_params_values
from pgadmin.tools.restore import get_restore_util_args, get_sql_util_args
from pgadmin.utils.route import BaseTestGenerator

DB_HOST = 'db.example.com'
DB_PORT = 5432
TUNNEL_HOST = '127.0.0.1'
TUNNEL_PORT = 54321


def _manager(tunnel):
    return MagicMock(version=180000, user='postgres',
                     use_ssh_tunnel=1 if tunnel else 0,
                     local_bind_host=TUNNEL_HOST,
                     local_bind_port=TUNNEL_PORT if tunnel else None,
                     connection_params={}, service=None,
                     kerberos_conn=False)


def _server():
    return MagicMock(host=DB_HOST, port=DB_PORT, username='postgres',
                     maintenance_db='postgres', connection_params={},
                     service=None)


def _backup(manager, server):
    with patch('pgadmin.utils.driver.get_driver', return_value=MagicMock()):
        return _get_args_params_values(
            dict(format='custom', schemas=[], tables=[], database='postgres'),
            MagicMock(), 'objects', 'test_backup_file', server, manager)


def _restore(manager, server):
    return get_restore_util_args(
        dict(format='custom', database='postgres'), manager, server,
        MagicMock(), MagicMock(), 'test_restore_file')


def _sql_restore(manager, server):
    return get_sql_util_args(dict(database='postgres'), manager, server,
                             'test_restore_file')


class UtilitySSHTunnelArgsTestCase(BaseTestGenerator):
    """The utilities' --host is the database host name, and --port the
    tunnel's local port when a tunnel is in use."""

    scenarios = [
        ('Backup over a tunnel', dict(build=_backup, tunnel=True)),
        ('Backup without a tunnel', dict(build=_backup, tunnel=False)),
        ('Restore over a tunnel', dict(build=_restore, tunnel=True)),
        ('Restore without a tunnel', dict(build=_restore, tunnel=False)),
        ('Plain restore over a tunnel',
         dict(build=_sql_restore, tunnel=True)),
        ('Plain restore without a tunnel',
         dict(build=_sql_restore, tunnel=False)),
    ]

    def setUp(self):
        # A pure argument-marshalling test: no server connection needed.
        pass

    def runTest(self):
        # utility_conninfo() needs the application context.
        with self.app.app_context():
            args = self.build(_manager(self.tunnel), _server())

        self.assertEqual(args[args.index('--host') + 1], DB_HOST)
        self.assertEqual(args[args.index('--port') + 1],
                         str(TUNNEL_PORT if self.tunnel else DB_PORT))
        self.assertNotIn(TUNNEL_HOST, args)


class UtilitySSHTunnelEnvTestCase(BaseTestGenerator):
    """The utility's environment routes it through the tunnel with
    PGHOSTADDR, in place of any hostaddr set for the server."""

    scenarios = [
        ('A tunnel sets PGHOSTADDR to its local address',
         dict(tunnel=True, params={}, expected=TUNNEL_HOST)),
        ('A tunnel replaces the server\'s hostaddr',
         dict(tunnel=True, params={'hostaddr': '192.0.2.1'},
              expected=TUNNEL_HOST)),
        ('Without a tunnel the server\'s hostaddr is kept',
         dict(tunnel=False, params={'hostaddr': '192.0.2.1'},
              expected='192.0.2.1')),
        ('Without a tunnel or a hostaddr none is set',
         dict(tunnel=False, params={}, expected=None)),
    ]

    def setUp(self):
        pass

    def runTest(self):
        # Skip __init__, which would create a Process row.
        p = BatchProcess.__new__(BatchProcess)
        p.id = 'test'
        p.env = dict()
        p.manager_obj = _manager(self.tunnel)
        p.manager_obj.connection_params = self.params

        with self.app.test_request_context(), \
                patch.dict(self.app.config, {'SERVER_MODE': False}), \
                patch.object(self.app, 'PGADMIN_RUNTIME', False):
            p.set_env_variables(_server())

        self.assertEqual(p.env.get('PGHOSTADDR'), self.expected)
