##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""login_password_crypt_key() decides whether the login form password is
used as the session's crypt key (issue #10140).

It must return the password only for the sources that authenticate with it
(internal, LDAP) and only when it is non-empty. For the token-based
sources (Kerberos, OAuth2, webserver) the form field must be ignored so it
cannot overwrite the random per-session key with a constant one; the same
goes for an empty password, which get_crypt_key() would pad to a known
constant. It must still return the password for a normal internal/LDAP
login, or saved database passwords could not be encrypted.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

from flask_login import user_logged_in

import config
from pgadmin import login_password_crypt_key
from pgadmin.utils.constants import INTERNAL, LDAP, KERBEROS, OAUTH2, WEBSERVER
from pgadmin.utils.route import BaseTestGenerator


class LoginPasswordCryptKeyTestCase(BaseTestGenerator):
    """The form password becomes the crypt key only for a non-empty
    password from an internal or LDAP login in server mode."""

    scenarios = [
        ('Internal login with a password uses it', dict(
            server_mode=True, auth_source=INTERNAL,
            form={'password': 'secret'}, expected='secret')),
        ('LDAP login with a password uses it', dict(
            server_mode=True, auth_source=LDAP,
            form={'password': 'ldap-pw'}, expected='ldap-pw')),
        ('Internal login with an empty password is ignored', dict(
            server_mode=True, auth_source=INTERNAL,
            form={'password': ''}, expected=None)),
        ('Internal login with no password field is ignored', dict(
            server_mode=True, auth_source=INTERNAL,
            form={}, expected=None)),
        ('OAuth2 user with a crafted password is ignored', dict(
            server_mode=True, auth_source=OAUTH2,
            form={'password': 'crafted'}, expected=None)),
        ('Kerberos user with a crafted password is ignored', dict(
            server_mode=True, auth_source=KERBEROS,
            form={'password': 'crafted'}, expected=None)),
        ('Webserver user with a crafted password is ignored', dict(
            server_mode=True, auth_source=WEBSERVER,
            form={'password': 'crafted'}, expected=None)),
        ('Desktop mode never uses the form password', dict(
            server_mode=False, auth_source=INTERNAL,
            form={'password': 'secret'}, expected=None)),
    ]

    def setUp(self):
        pass

    def runTest(self):
        user = SimpleNamespace(auth_source=self.auth_source)
        result = login_password_crypt_key(user, self.form, self.server_mode)
        self.assertEqual(result, self.expected)

    def tearDown(self):
        pass


class StoreCryptKeySignalWiringTestCase(BaseTestGenerator):
    """The user_logged_in handler must store the key that
    login_password_crypt_key() returns, and store nothing when it returns
    None. This exercises the real signal handler's wiring, not just the
    helper (#10140)."""

    scenarios = [
        ('Internal login stores the form password as the key', dict(
            auth_source=INTERNAL, form={'password': 'secret'},
            server_mode=True, expected='secret')),
        ('OAuth2 user crafted password is not stored', dict(
            auth_source=OAUTH2, form={'password': 'crafted'},
            server_mode=True, expected=None)),
        ('Empty password is not stored', dict(
            auth_source=INTERNAL, form={'password': ''},
            server_mode=True, expected=None)),
        ('Desktop mode stores nothing', dict(
            auth_source=INTERNAL, form={'password': 'secret'},
            server_mode=False, expected=None)),
    ]

    def setUp(self):
        # Invoke only the store_crypt_key receiver, isolated from the other
        # user_logged_in receivers (language, server discovery, ...).
        self.handler = next(
            (r for r in user_logged_in.receivers_for(self.app)
             if getattr(r, '__name__', '') == 'store_crypt_key'), None)

    def runTest(self):
        self.assertIsNotNone(
            self.handler, 'store_crypt_key is not connected to '
            'user_logged_in; the wiring under test is missing.')

        mock_user = MagicMock()
        mock_user.auth_source = self.auth_source
        mock_user.id = 424242
        mock_key_manager = MagicMock()

        saved_mode = config.SERVER_MODE
        saved_key_manager = self.app.keyManager
        config.SERVER_MODE = self.server_mode
        self.app.keyManager = mock_key_manager
        try:
            with self.app.test_request_context(
                    '/login', method='POST', data=self.form):
                self.handler(self.app, user=mock_user)
        finally:
            self.app.keyManager = saved_key_manager
            config.SERVER_MODE = saved_mode

        if self.expected is None:
            mock_key_manager.set.assert_not_called()
        else:
            mock_key_manager.set.assert_called_once_with(self.expected)

    def tearDown(self):
        pass
