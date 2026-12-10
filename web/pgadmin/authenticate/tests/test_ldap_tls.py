##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################
import ssl
from unittest.mock import MagicMock, patch

import config
from pgadmin.authenticate.ldap import PgAdminTls
from pgadmin.utils.route import BaseTestGenerator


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
