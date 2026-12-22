##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Only the OAuth2 callback of a login started from the login page hands
the language picked there to the sign-in hook, and a renewal saves no
language (issue #5692)."""

import unittest
from unittest.mock import MagicMock, patch

import config
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils


class OAuth2LoginLanguageCallbackTestCase(BaseTestGenerator):

    scenarios = [
        ('Login from the login page', dict(
            provider='entra', renewal=False, expected='ja',
            saved=['ja'])),
        # A renewal is no sign-in from the login page, so the session's
        # language must not be saved after a preference reset either.
        ('Renewal saves no language', dict(
            provider='entra', renewal=True, expected=None, saved=[])),
        ('Expired provider context', dict(
            provider=None, renewal=False, expected=None, saved=[])),
    ]

    @classmethod
    def setUpClass(cls):
        # Each callback logs the shared test client in or out.
        cls.tester.logout()

    @classmethod
    def tearDownClass(cls):
        cls.tester.logout()
        with cls.tester.session_transaction() as sess:
            sess.pop('_flashes', None)
        utils.login_tester_account(cls.tester)

    def setUp(self):
        unittest.TestCase.setUp(self)
        # The /oauth2 routes are only registered in server mode.
        if not config.SERVER_MODE:
            self.skipTest('Server-mode rules need a server-mode run.')

    def runTest(self):
        with self.tester.session_transaction() as sess:
            sess['oauth2_login_language'] = 'ja'
            sess['PGADMIN_LANGUAGE'] = 'it'
            if self.provider:
                sess['oauth2_current_client'] = self.provider
            else:
                sess.pop('oauth2_current_client', None)
            if self.renewal:
                sess['oauth2_renew_user'] = 1

        from flask import current_app
        from flask_login import user_logged_in
        from pgadmin import Preferences
        hook = next(r for r in user_logged_in.receivers_for(self.app)
                    if getattr(r, '__name__', '') == 'register_language')
        seen = []
        preferences = MagicMock()

        def login():
            from flask import g
            seen.append(g.get('oauth2_login_language'))
            # The other user_logged_in receivers need a real user.
            hook(current_app, user=MagicMock(id=1))
            return True, ''

        manager = MagicMock()
        manager.login.side_effect = login
        manager.as_dict.return_value = {}
        with patch('pgadmin.authenticate.get_auth_sources',
                   return_value=MagicMock()), \
                patch('pgadmin.authenticate.AuthSourceManager',
                      return_value=manager), \
                patch.object(Preferences, 'raw_value', return_value=None), \
                patch.object(Preferences, 'module',
                             return_value=preferences):
            self.tester.get('/oauth2/authorize')

        if self.provider:
            self.assertEqual(seen, [self.expected])
        else:
            self.assertEqual(seen, [])
        saved = preferences.preference.return_value.set.call_args_list
        self.assertEqual([c.args[0] for c in saved], self.saved)
        with self.tester.session_transaction() as sess:
            self.assertNotIn('oauth2_login_language', sess)
            sess.pop('PGADMIN_LANGUAGE', None)
