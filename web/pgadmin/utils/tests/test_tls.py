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
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import certifi
import config
import requests
import urllib3
from pgadmin.utils.route import BaseTestGenerator
import pgadmin.utils.tls as tls
from pgadmin.utils.tls import ca_file_env, create_ssl_context, get_ca_file


class TestGetCaFile(BaseTestGenerator):
    """Check which CA bundle pgAdmin's outbound HTTPS requests verify
    against. The Python in the macOS app has no usable default CA store, so
    the default must never fall through to it."""

    scenarios = [
        ('An existing CA_FILE is used', dict(ca_file='existing',
                                             expected='existing')),
        ('A missing CA_FILE falls back to certifi',
         dict(ca_file='/nonexistent/cacert.pem', expected='certifi')),
        ('CA_FILE of None selects Python\'s defaults',
         dict(ca_file=None, expected=None)),
        ('An empty CA_FILE selects Python\'s defaults',
         dict(ca_file='', expected=None)),
    ]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        with tempfile.NamedTemporaryFile(suffix='.pem') as tmp:
            ca_file = tmp.name if self.ca_file == 'existing' \
                else self.ca_file
            expected = {'existing': tmp.name,
                        'certifi': certifi.where()}.get(self.expected,
                                                        self.expected)
            with patch.object(config, 'CA_FILE', ca_file):
                self.assertEqual(get_ca_file(), expected)
                self.assertEqual(
                    ca_file_env(),
                    {'SSL_CERT_FILE': expected} if expected else {})


class TestCertifiMissing(BaseTestGenerator):
    """Without certifi, a missing CA_FILE leaves Python's defaults."""

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        with patch.object(config, 'CA_FILE', '/nonexistent/cacert.pem'), \
                patch.dict(sys.modules, {'certifi': None}):
            self.assertIsNone(get_ca_file())


class TestCreateSslContext(BaseTestGenerator):
    """The shared context verifies against get_ca_file() and refuses
    anything older than TLS 1.3 by default."""

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        with patch.object(config, 'CA_FILE', '/nonexistent/cacert.pem'), \
                patch.object(config, 'TLS_MIN_VERSION', 'TLSv1.3'), \
                patch('pgadmin.utils.tls.ssl.create_default_context',
                      wraps=ssl.create_default_context) as mock_ctx:
            context = create_ssl_context()
        mock_ctx.assert_called_once_with(cafile=certifi.where())
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_3)


class TestTlsSettings(BaseTestGenerator):
    """TLS_MIN_VERSION is applied (an invalid value falls back to TLS 1.3
    with a warning) and TLS_GROUPS is applied only where set_groups exists,
    with a single warning otherwise."""

    scenarios = [
        ('TLSv1.2', dict(value='TLSv1.2', expected='TLSv1_2', warns=False)),
        ('TLSv1.3', dict(value='TLSv1.3', expected='TLSv1_3', warns=False)),
        ('Unknown string', dict(value='TLSv1.1', expected='TLSv1_3',
                                warns=True)),
        ('Not a string', dict(value=None, expected='TLSv1_3', warns=True)),
    ]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with patch.object(config, 'TLS_MIN_VERSION', self.value), \
                patch.object(config, 'TLS_GROUPS', None), \
                patch.object(tls, '_version_warned', False), \
                patch.object(tls._logger, 'warning') as mock_warn:
            self.assertIs(tls.apply_tls_settings(context), context)
            tls.apply_tls_settings(context)
        self.assertEqual(context.minimum_version,
                         getattr(ssl.TLSVersion, self.expected))
        # The warning is logged once, however often the setting is read.
        self.assertEqual(mock_warn.call_count, 1 if self.warns else 0)


class TestTlsGroups(BaseTestGenerator):
    """TLS_GROUPS goes to set_groups when it exists, else warns once."""

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        with_groups = MagicMock()
        with patch.object(config, 'TLS_GROUPS', 'X25519MLKEM768:X25519'), \
                patch.object(tls._logger, 'warning') as mock_warn:
            tls.apply_tls_settings(with_groups)
            with_groups.set_groups.assert_called_once_with(
                'X25519MLKEM768:X25519')
            mock_warn.assert_not_called()

            # A context without set_groups, as on Python before 3.15.
            without = MagicMock(spec=['minimum_version'])
            with patch.object(tls, '_groups_warned', False):
                tls.apply_tls_settings(without)
                tls.apply_tls_settings(without)
            self.assertEqual(mock_warn.call_count, 1)

        # A list OpenSSL rejects (Python 3.15+ raises ssl.SSLError) logs
        # one error and leaves the default groups, rather than raising.
        rejecting = MagicMock()
        rejecting.set_groups.side_effect = ssl.SSLError('bad groups')
        with patch.object(config, 'TLS_GROUPS', 'NOT-A-GROUP'), \
                patch.object(tls, '_groups_error_logged', False), \
                patch.object(tls._logger, 'error') as mock_error:
            self.assertIs(tls.apply_tls_settings(rejecting), rejecting)
            tls.apply_tls_settings(rejecting)
        self.assertEqual(mock_error.call_count, 1)
        self.assertIn('TLS_GROUPS', mock_error.call_args.args[0])

        # Unset groups never touch set_groups.
        with_groups.reset_mock()
        with patch.object(config, 'TLS_GROUPS', None):
            tls.apply_tls_settings(with_groups)
        with_groups.set_groups.assert_not_called()


class TestContextReachesPools(BaseTestGenerator):
    """The context from create_ssl_context() is what the urllib3 pools,
    the requests adapter and the OAuth2 session end up using."""

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        from pgadmin.misc.cloud.utils import get_my_ip
        from pgacloud.utils.starfleet_api import StarfleetClient
        from pgadmin.utils.tls_requests import TLSAdapter, create_session

        context = ssl.create_default_context()
        with patch('pgadmin.misc.cloud.utils.create_ssl_context',
                   return_value=context), \
                patch('pgadmin.misc.cloud.utils.urllib3.PoolManager'
                      ) as mock_pool:
            mock_pool.return_value.request.return_value.data = b'192.0.2.1'
            get_my_ip()
        self.assertIs(mock_pool.call_args.kwargs['ssl_context'], context)

        pool = StarfleetClient(ssl_context=context)._http
        self.assertIs(pool.connection_pool_kw['ssl_context'], context)

        # requests: every connection gets a context with the TLS settings.
        with patch.object(config, 'TLS_MIN_VERSION', 'TLSv1.3'):
            adapter = create_session().get_adapter('https://example.com/')
        self.assertIsInstance(adapter, TLSAdapter)
        request = MagicMock(url='https://example.com/')
        _, kw = adapter.build_connection_pool_key_attributes(request, True)
        self.assertIs(kw['ssl_context'], adapter._tls_context)
        self.assertEqual(adapter._tls_context.minimum_version,
                         ssl.TLSVersion.TLSv1_3)
        # The hostname check is left to urllib3, which does it after the
        # handshake; urllib3 1.x cannot reach an IP address host with
        # check_hostname on.
        self.assertEqual(adapter._tls_context.verify_mode,
                         ssl.CERT_REQUIRED)
        self.assertFalse(adapter._tls_context.check_hostname)

        # verify=False: a non-verifying context, not ssl_minimum_version
        # (which urllib3 1.26 rejects as a pool key).
        _, kw = adapter.build_connection_pool_key_attributes(request, False)
        self.assertNotIn('ssl_minimum_version', kw)
        context = kw['ssl_context']
        self.assertEqual(context.verify_mode, ssl.CERT_NONE)
        self.assertFalse(context.check_hostname)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_3)

        # The kwargs build a real urllib3 pool in every verify mode.
        with tempfile.TemporaryDirectory() as ca_dir:
            for verify in (False, True, certifi.where(), ca_dir):
                host_params, kw = \
                    adapter.build_connection_pool_key_attributes(
                        request, verify)
                pool = urllib3.PoolManager().connection_from_host(
                    **host_params, pool_kwargs=kw)
                self.assertIs(pool.conn_kw['ssl_context'], kw['ssl_context'])

                # Through an https:// proxy, the TLS connection to the
                # proxy uses the same context as the one to the origin,
                # with urllib3 2; urllib3 1.x keeps its own.
                proxy_pool = adapter.proxy_manager_for(
                    'https://proxy.example.com:3128').connection_from_host(
                        **host_params, pool_kwargs=kw)
                self.assertIs(proxy_pool.conn_kw['ssl_context'],
                              kw['ssl_context'])
                if urllib3.__version__.startswith('1.'):
                    self.assertIsNone(proxy_pool.proxy_config.ssl_context)
                else:
                    self.assertIs(proxy_pool.proxy_config.ssl_context,
                                  kw['ssl_context'])

        # An http:// proxy carries no TLS of its own, so requests'
        # ProxyManager is used as it is.
        self.assertIs(
            type(adapter.proxy_manager_for('http://proxy.example.com:3128')),
            urllib3.ProxyManager)

        # The OAuth2 login client's sessions use the same adapter.
        from pgadmin.authenticate.oauth2 import _TLSOAuth2App
        oauth_session = _TLSOAuth2App.client_cls(client_id='test-client')
        self.assertIsInstance(
            oauth_session.get_adapter('https://example.com/'), TLSAdapter)


class TestCustomCaBundle(BaseTestGenerator):
    """When verify is a CA bundle path, only that bundle is trusted: its
    context holds that bundle's certificates and nothing else."""

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        from pgadmin.utils.tls_requests import TLSAdapter

        # A bundle holding just the first certificate of certifi's.
        with open(certifi.where()) as f:
            pem = f.read()
        end = '-----END CERTIFICATE-----'
        first = pem[pem.index('-----BEGIN CERTIFICATE-----'):
                    pem.index(end) + len(end)] + '\n'

        with patch.object(config, 'TLS_MIN_VERSION', 'TLSv1.3'):
            adapter = TLSAdapter()
        request = MagicMock(url='https://example.com/')
        # Windows will not reopen a NamedTemporaryFile that is still
        # open, so write the bundle and close it before it is read.
        fd, bundle_path = tempfile.mkstemp(suffix='.pem')
        self.addCleanup(os.remove, bundle_path)
        with os.fdopen(fd, 'w') as f:
            f.write(first)
        _, kw = adapter.build_connection_pool_key_attributes(
            request, bundle_path)
        context = kw['ssl_context']
        self.assertIsNot(context, adapter._tls_context)
        # Only the bundle is trusted. It is loaded up front so that it is
        # there for the connection to an https:// proxy too.
        self.assertEqual(context.cert_store_stats()['x509_ca'], 1)
        self.assertEqual(kw['ca_certs'], bundle_path)

        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertFalse(context.check_hostname)
        self.assertEqual(context.minimum_version,
                         ssl.TLSVersion.TLSv1_3)

        # The same path reuses the context, so pools are reused.
        _, again = adapter.build_connection_pool_key_attributes(
            request, bundle_path)
        self.assertIs(again['ssl_context'], context)

        # A bundle that cannot be loaded is reported as requests reports
        # one, so callers that handle SSLError still do.
        fd, bad_path = tempfile.mkstemp(suffix='.pem')
        self.addCleanup(os.remove, bad_path)
        with os.fdopen(fd, 'w') as f:
            f.write('not a PEM certificate\n')
        with self.assertRaises(requests.exceptions.SSLError):
            adapter.build_connection_pool_key_attributes(request, bad_path)
