##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Verify, through the login endpoint, that a Kerberos login is logged in
to the account of the authenticated principal only.

A Kerberos user who types another Kerberos user's principal must still be
logged in as themselves.

A POST carrying a password does not try Kerberos at all, so that a wrong
internal password is always counted: a Kerberos login posts none. Before
that, with internal authentication listed before Kerberos, such a POST let
Flask-Security's validation set form.user to the account whose email was
typed, although its password did not match; that the sources still log in
only their own account is checked in test_auth_source_user_binding.

The Kerberos ticket check is stubbed out, so neither GSSAPI nor the
Kerberos blueprint is needed.
"""

from unittest.mock import MagicMock, patch

import config as app_config
from pgAdmin4 import app
from pgadmin.authenticate.registry import AuthSourceRegistry
from pgadmin.model import db, User
from pgadmin.utils.constants import INTERNAL, KERBEROS
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils
from regression.python_test_utils.user_utils import add_user

AUTHENTICATED = 'krb-e2e-authenticated@EXAMPLE.COM'
TYPED = 'krb-e2e-typed@EXAMPLE.COM'


class KerberosLoginAuthSourceTestCase(BaseTestGenerator):
    """The account logged in is the authenticated principal's."""

    scenarios = [
        ('Kerberos user types another Kerberos user\'s principal',
         dict(auth_source=[INTERNAL, KERBEROS], password='',
              expect=AUTHENTICATED)),
        ('A POST with a password does not try Kerberos',
         dict(auth_source=[INTERNAL, KERBEROS], password='any-password',
              expect=None)),
    ]

    @classmethod
    def setUpClass(cls):
        cls.tester.logout()

    def setUp(self):
        if not app_config.SERVER_MODE:
            self.skipTest('Kerberos authentication needs server mode.')

        # Make sure the Kerberos source is registered.
        import pgadmin.authenticate.kerberos  # noqa: F401

        self.addCleanup(setattr, app_config, 'AUTHENTICATION_SOURCES',
                        app_config.AUTHENTICATION_SOURCES)
        app_config.AUTHENTICATION_SOURCES = self.auth_source

        self.authenticated_uid = add_user(self, AUTHENTICATED, KERBEROS)
        add_user(self, TYPED, KERBEROS, role_name='Administrator')

    def _login_and_read_session(self):
        """Run one Kerberos login with a fixed SPNEGO token and return
        (negotiate_called, logged_in_user_id, pass_enc_key)."""
        source = AuthSourceRegistry._registry[KERBEROS]
        context = MagicMock(initiator_name=AUTHENTICATED)

        # authenticate() reads KERBEROS_AUTH_AVAILABLE from its own module,
        # which may have been re-imported since this module was loaded.
        with patch.dict(source.authenticate.__globals__,
                        {'KERBEROS_AUTH_AVAILABLE': True}), \
                patch.object(source, 'negotiate_start',
                             return_value=[True, context]) as negotiate:
            self.tester.login(TYPED, self.password, True,
                              headers={'Authorization': 'Negotiate CTOKEN'})

        with self.tester.session_transaction() as sess:
            return negotiate.called, sess.get('_user_id'), \
                sess.get('pass_enc_key')

    def runTest(self):
        negotiate_called, user_id, key1 = self._login_and_read_session()

        expected_id = None
        if self.expect:
            with self.app.app_context():
                expected = db.session.get(User, self.authenticated_uid)
                expected_id = expected.get_id()
        self.assertEqual(negotiate_called, bool(self.expect))
        self.assertEqual(user_id, expected_id)

        if self.expect:
            # The password encryption key must be random, not derived from
            # the SPNEGO token (whose start is a fixed ASN.1 header and the
            # token length - much the same for every user, #10140).
            self.assertGreaterEqual(len(key1), 32)

            # Discriminating check: a second login with the identical token
            # must still get a different key. A token-derived key would
            # repeat; a random one cannot.
            self.tester.logout()
            _, _, key2 = self._login_and_read_session()
            self.assertGreaterEqual(len(key2), 32)
            self.assertNotEqual(key1, key2)

    def tearDown(self):
        self.tester.logout()

    @classmethod
    def tearDownClass(cls):
        cls.tester.logout()
        app_config.AUTHENTICATION_SOURCES = [INTERNAL]
        app_config.PGADMIN_EXTERNAL_AUTH_SOURCE = INTERNAL
        app.PGADMIN_EXTERNAL_AUTH_SOURCE = INTERNAL
        utils.login_tester_account(cls.tester)
