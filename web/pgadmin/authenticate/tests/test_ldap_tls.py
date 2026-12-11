##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################
import os
import ssl
from unittest.mock import MagicMock, patch

import config
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils.test_utils import load_ldap_auth_source

# pgAdmin only loads the LDAP source when it is configured, so load it here.
PgAdminTls = load_ldap_auth_source().PgAdminTls


class TestLdapTls(BaseTestGenerator):
    """LDAP over TLS uses TLS_MIN_VERSION instead of pinning TLS 1.2."""

    scenarios = [
        ('Default is TLS 1.3', dict(setting='TLSv1.3',
                                    expected=ssl.TLSVersion.TLSv1_3)),
        ('TLSv1.2 is honoured', dict(setting='TLSv1.2',
                                     expected=ssl.TLSVersion.TLSv1_2)),
        ('Invalid value falls back to TLS 1.3',
         dict(setting='bogus', expected=ssl.TLSVersion.TLSv1_3)),
    ]

    def runTest(self):
        tls = PgAdminTls(validate=ssl.CERT_NONE)
        connection = MagicMock()

        with patch.object(config, 'TLS_MIN_VERSION', self.setting), \
                patch.object(ssl.SSLContext, 'wrap_socket',
                             autospec=True) as wrap_socket:
            tls.wrap_socket(connection)

        wrap_socket.assert_called_once()
        context = wrap_socket.call_args.args[0]
        self.assertEqual(context.minimum_version, self.expected)
        self.assertEqual(context.verify_mode, ssl.CERT_NONE)
        self.assertFalse(context.check_hostname)
        self.assertIs(connection.socket, wrap_socket.return_value)


class TestLdapTlsVerification(BaseTestGenerator):
    """With certificate validation on, the CA is loaded and ldap3's host
    name check still runs after the handshake."""

    scenarios = [('CERT_REQUIRED with handshake', dict())]

    def runTest(self):
        import certifi
        ca_file = certifi.where()
        self.assertTrue(os.path.isfile(ca_file))
        tls = PgAdminTls(validate=ssl.CERT_REQUIRED, ca_certs_file=ca_file,
                         valid_names=['ldap.example.com'])
        connection = MagicMock()
        connection.server.host = 'ldap.example.com'

        with patch.object(ssl.SSLContext, 'wrap_socket',
                          autospec=True) as wrap_socket, \
                patch.object(ssl.SSLContext,
                             'load_verify_locations') as load_ca, \
                patch('pgadmin.authenticate.ldap.check_hostname') as check:
            tls.wrap_socket(connection, do_handshake=True)

        context = wrap_socket.call_args.args[0]
        load_ca.assert_called_once_with(ca_file, None, None)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertFalse(context.check_hostname)
        check.assert_called_once_with(
            wrap_socket.return_value, 'ldap.example.com',
            ['ldap.example.com'])
