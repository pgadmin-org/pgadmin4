##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Test Connection tests a server with its server authentication method:
it refuses what saving the server would refuse, before any token is
requested; it connects a token server with a token, not a password typed
in the dialog; and it offers "Sign in again" when only a new sign-in can
get the token."""

import json
import unittest
from unittest.mock import patch

from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils

VERIFY_FULL = {'name': 'sslmode', 'value': 'verify-full'}
REQUIRE = {'name': 'sslmode', 'value': 'require'}
CONNECT = 'pgadmin.utils.driver.psycopg3.connection.Connection.connect'
TOKEN_CONNECTION = 'pgadmin.utils.token_auth.token_connection'
LIBPQ_VERSION = 'pgadmin.utils.pg_oauth2.loaded_libpq_version'
LIBPQ_18 = 180000
LIBPQ_17 = 170006


class ServerTestConnectionAuthMethodTestCase(BaseTestGenerator):

    scenarios = [
        ('Test an oauth_direct server without sslmode verify-full',
         dict(auth_method='oauth_direct', ssl=REQUIRE, expected=400,
              message='verify-full')),
        ('Test an oauth_exchange server on a Unix-domain socket',
         dict(auth_method='oauth_exchange', host='/var/run/postgresql',
              expected=400, message='TCP')),
        ('Test an oauth_direct server with Kerberos',
         dict(auth_method='oauth_direct', kerberos_conn=True,
              expected=400, message='Kerberos')),
        ('Test a server with an unknown authentication method',
         dict(auth_method='no-such-method', expected=400,
              message='no-such-method')),
        ('Test an oauth_exchange server on libpq 17',
         dict(auth_method='oauth_exchange', libpq_version=LIBPQ_17,
              expected=400, message='needs libpq 18 or later')),
        ('Test a password server on libpq 17',
         dict(auth_method='password', libpq_version=LIBPQ_17, expected=200,
              connects=True)),
        ('Test an oauth_direct server with sslmode verify-full',
         dict(auth_method='oauth_direct', expected=200, connects=True)),
        ('Test a password server still sends its password',
         dict(auth_method='password', expected=200, connects=True)),
        ('Test an oauth_direct server whose login needs renewing',
         dict(auth_method='oauth_direct', expected=428, connects=True,
              sign_in_again=True)),
    ]

    host = 'database.example.test'
    ssl = VERIFY_FULL
    kerberos_conn = False
    message = None
    connects = False
    sign_in_again = False
    libpq_version = LIBPQ_18

    def setUp(self):
        # The connection is mocked, so no PostgreSQL server is needed.
        unittest.TestCase.setUp(self)

    def _payload(self):
        return {
            'gid': utils.SERVER_GROUP,
            'name': 'pga_test_connection_token_probe',
            'host': self.host,
            'port': 5432,
            'db': 'postgres',
            'username': 'user@example.test',
            'password': 'typed-in-the-dialog',
            'role': None,
            'service': None,
            'kerberos_conn': self.kerberos_conn,
            'auth_method': self.auth_method,
            'connection_params': [self.ssl],
        }

    def runTest(self):
        seen = {}
        sign_in_again = self.sign_in_again

        def fake_connect(conn, **kwargs):
            seen['auth_method'] = conn.manager.auth_method
            seen['password'] = kwargs.get('password')
            conn.sign_in_again = sign_in_again
            if sign_in_again:
                return False, 'The identity provider needs a new sign-in.'
            return True, None

        # Nothing may ask for a token when the method is refused.
        with patch(CONNECT, autospec=True, side_effect=fake_connect), \
                patch(TOKEN_CONNECTION) as token_connection, \
                patch(LIBPQ_VERSION, return_value=self.libpq_version):
            response = self.tester.post(
                '/browser/server/test_connection/{0}/'.format(
                    utils.SERVER_GROUP),
                data=json.dumps(self._payload()),
                content_type='html/json')
            token_connection.assert_not_called()

        self.assertEqual(response.status_code, self.expected, response.data)
        result = json.loads(response.data)

        if not self.connects:
            self.assertEqual(seen, {}, 'A refused server was connected.')
            self.assertIn(self.message, result['errormsg'])
            return

        self.assertEqual(seen['auth_method'], self.auth_method)
        if self.auth_method == 'password':
            self.assertIsNotNone(seen['password'])
        else:
            self.assertIsNone(
                seen['password'],
                'A token server was sent the password typed in the dialog.')

        if self.sign_in_again:
            self.assertTrue(result['result']['sign_in_again'])
            self.assertIn('new sign-in', result['result']['errmsg'])
        else:
            self.assertEqual(result['success'], 1)
