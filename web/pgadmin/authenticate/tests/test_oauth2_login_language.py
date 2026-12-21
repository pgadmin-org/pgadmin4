##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Only the OAuth2 callback of a login started from the login page hands
the language picked there to the sign-in hook (issue #5692)."""

import unittest
from unittest.mock import MagicMock, patch

import config
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils


class OAuth2LoginLanguageCallbackTestCase(BaseTestGenerator):

    scenarios = [
        ('Login from the login page', dict(
            provider='entra', renewal=False, expected='ja')),
        ('Renewal ignores a stale choice', dict(
            provider='entra', renewal=True, expected=None)),
        ('Expired provider context', dict(
            provider=None, renewal=False, expected=None)),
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
            if self.provider:
                sess['oauth2_current_client'] = self.provider
            else:
                sess.pop('oauth2_current_client', None)
            if self.renewal:
                sess['oauth2_renew_user'] = 1

        seen = []

        def login():
            from flask import g
            seen.append(g.get('oauth2_login_language'))
            return True, ''

        manager = MagicMock()
        manager.login.side_effect = login
        manager.as_dict.return_value = {}
        with patch('pgadmin.authenticate.get_auth_sources',
                   return_value=MagicMock()), \
                patch('pgadmin.authenticate.AuthSourceManager',
                      return_value=manager):
            self.tester.get('/oauth2/authorize')

        if self.provider:
            self.assertEqual(seen, [self.expected])
        else:
            self.assertEqual(seen, [])
        with self.tester.session_transaction() as sess:
            self.assertNotIn('oauth2_login_language', sess)
