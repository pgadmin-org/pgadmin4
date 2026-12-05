##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The connection string shown in the UI must not carry a secret.

A shared server's other users are shown this string, and a secret in it is
the owner's. The string used to connect still has the real values."""

import unittest
from unittest.mock import patch

import psycopg

import config
from pgadmin.utils.route import BaseTestGenerator

import pgadmin.utils.driver.psycopg3.server_manager as server_manager

SECRET = 'secret-value-example'

# oauth_client_secret is a libpq 18 option; an older libpq rejects it.
LIBPQ_HAS_OAUTH = psycopg.pq.version() >= 180000


def _fake_make_conninfo(conninfo='', **kwargs):
    """A deterministic stand-in for psycopg's make_conninfo: key=value
    pairs of the keyword arguments that are not None."""
    return ' '.join('{0}={1}'.format(k, v) for k, v in kwargs.items()
                    if v is not None)


def _parse(conninfo):
    return dict(item.split('=', 1) for item in conninfo.split(' ') if item)


class ConnectionStringMasksSecretsTestCase(BaseTestGenerator):
    """Every secret is masked in the displayed string only."""

    scenarios = [
        ('password argument',
         dict(params={}, password=SECRET, key='password')),
        ('password connection parameter',
         dict(params={'password': SECRET}, key='password')),
        ('sslpassword connection parameter',
         dict(params={'sslpassword': SECRET}, key='sslpassword')),
        ('oauth_client_secret connection parameter',
         dict(params={'oauth_client_secret': SECRET},
              key='oauth_client_secret')),
    ]

    password = None

    def setUp(self):
        # No server needed: skip BaseTestGenerator's setup.
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        if self.key == 'oauth_client_secret' and not LIBPQ_HAS_OAUTH:
            self.skipTest('The installed libpq does not know '
                          'oauth_client_secret.')

        manager = server_manager.ServerManager.__new__(
            server_manager.ServerManager)
        manager.host = '127.0.0.1'
        manager.port = 5432
        manager.use_ssh_tunnel = False
        manager.service = None
        manager.connection_params = dict(self.params)
        manager.kerberos_conn = False

        patches = [
            patch.dict(self.app.config, {'SERVER_MODE': False}),
            patch.object(config, 'SERVER_MODE', False),
            patch.object(server_manager, 'make_conninfo',
                         _fake_make_conninfo),
            patch.object(server_manager,
                         'is_valid_connection_param_key',
                         return_value=True),
        ]
        with self.app.test_request_context():
            for p in patches:
                p.start()
            try:
                dsn = manager.create_connection_string(
                    'postgres', 'alice', password=self.password)
            finally:
                for p in reversed(patches):
                    p.stop()

        shown = _parse(manager.display_connection_string)
        used = _parse(dsn)

        self.assertEqual(shown[self.key], 'xxxxxxx')
        self.assertNotIn(SECRET, manager.display_connection_string)
        # The string used to connect keeps the real value.
        self.assertEqual(used[self.key], SECRET)
