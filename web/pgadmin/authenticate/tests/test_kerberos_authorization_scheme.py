##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Kerberos authentication must only succeed for a ticket that GSSAPI
verified: an Authorization header of another scheme, or a Negotiate one
without a token, is refused with the Negotiate challenge, as when there
is no header at all.

KerberosAuthentication.authenticate() is called directly in a request
context, with negotiate_start() mocked, so neither GSSAPI nor a key
distribution center is needed, and the Kerberos blueprint need not be
registered.
"""

from unittest.mock import patch

import config
from pgadmin.utils.route import BaseTestGenerator


class _Context:
    initiator_name = 'user@EXAMPLE.COM'


class KerberosAuthorizationSchemeTestCase(BaseTestGenerator):
    """Checks the result of authenticate() for each Authorization header
    shape, and which token, if any, is passed to negotiate_start()."""

    scenarios = [
        ('No Authorization header is refused',
         dict(authorization=None, token=None, verified=False)),
        ('Basic scheme is refused without negotiation',
         dict(authorization='Basic eDp5', token=None, verified=False)),
        ('Bearer scheme is refused without negotiation',
         dict(authorization='Bearer notatoken', token=None,
              verified=False)),
        ('Negotiate without a token is refused',
         dict(authorization='Negotiate', token=None, verified=False)),
        ('Lower case negotiate is verified like Negotiate',
         dict(authorization='negotiate CTOKEN', token='CTOKEN',
              verified=False)),
        ('Unverified Negotiate token is refused',
         dict(authorization='Negotiate CTOKEN', token='CTOKEN',
              verified=False)),
        ('Verified Negotiate token logs in its principal',
         dict(authorization='Negotiate CTOKEN', token='CTOKEN',
              verified=True)),
    ]

    # Pure request logic: no Postgres server interaction needed.
    def setUp(self):
        self._auto_create = config.KRB_AUTO_CREATE_USER

    def tearDown(self):
        config.KRB_AUTO_CREATE_USER = self._auto_create

    def runTest(self):
        from pgadmin.authenticate import kerberos

        # Leave the configuration database alone.
        config.KRB_AUTO_CREATE_USER = False

        if self.verified:
            negotiated = (True, _Context())
        else:
            negotiated = (False, Exception('Invalid token'))

        headers = {}
        if self.authorization is not None:
            headers['Authorization'] = self.authorization

        with self.app.test_request_context(
                '/authenticate/login', method='POST', headers=headers,
                data={'email': 'user@EXAMPLE.COM'}), \
                patch.object(kerberos, 'KERBEROS_AUTH_AVAILABLE', True), \
                patch.object(kerberos, 'render_template',
                             return_value=''), \
                patch.object(kerberos.KerberosAuthentication,
                             'negotiate_start',
                             return_value=negotiated) as negotiate_start, \
                patch.object(kerberos.KerberosAuthentication,
                             'negotiate_end'):
            status, msg = kerberos.KerberosAuthentication().authenticate(
                None)

        if self.token is None:
            negotiate_start.assert_not_called()
        else:
            negotiate_start.assert_called_once_with(self.token)

        if self.verified:
            self.assertTrue(status)
            self.assertEqual(msg, {'username': 'user@EXAMPLE.COM'})
            return

        self.assertFalse(status)
        if self.token is None:
            self.assertEqual(msg.status_code, 401)
            self.assertEqual(msg.headers.get('WWW-Authenticate'),
                             'Negotiate')


class GetNegotiateTokenTestCase(BaseTestGenerator):
    """get_negotiate_token() returns the token only for a well-formed
    'Negotiate <token>' header. A header with a scheme but no token (e.g.
    a bare 'Negotiate') must give None, not raise IndexError, which is the
    bug the update_ticket and authenticate paths hit before this fix.
    """

    scenarios = [
        ('None header', dict(header=None, expected=None)),
        ('Empty header', dict(header='', expected=None)),
        ('Bare Negotiate (no token) is None, not IndexError',
         dict(header='Negotiate', expected=None)),
        ('Negotiate with trailing space only', dict(header='Negotiate ',
                                                    expected=None)),
        ('Basic scheme', dict(header='Basic eDp5', expected=None)),
        ('Bearer scheme', dict(header='Bearer abc', expected=None)),
        ('Negotiate with a token', dict(header='Negotiate CTOKEN',
                                        expected='CTOKEN')),
        ('Lower-case negotiate (RFC 7235 is case-insensitive)',
         dict(header='negotiate CTOKEN', expected='CTOKEN')),
        ('Negotiate with extra parts is rejected',
         dict(header='Negotiate CTOKEN extra', expected=None)),
    ]

    def setUp(self):
        pass

    def runTest(self):
        from pgadmin.authenticate.kerberos import get_negotiate_token
        self.assertEqual(get_negotiate_token(self.header), self.expected)
