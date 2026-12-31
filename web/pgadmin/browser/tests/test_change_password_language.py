##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A password change signs the user in again, but must not save a UI
language as a sign-in from the login page would (issue #5692)."""

import json
from unittest.mock import patch

from pgadmin.browser.tests import \
    test_change_password_invalidates_sessions as sessions


class ChangePasswordLanguageTestCase(
        sessions.ChangePasswordInvalidatesSessionsTestCase):

    scenarios = [
        ('A password change marks its sign-in as a re-login', dict(
            current_password='initial_password',
            new_password='reassigned_password')),
    ]

    def runTest(self):
        from flask import g
        import pgadmin.browser as browser
        relogin = []
        real_login_user = browser.login_user

        def login_user(*args, **kwargs):
            relogin.append(g.get('relogin'))
            return real_login_user(*args, **kwargs)

        response = self.tester.get('/browser/change_password',
                                   follow_redirects=True)
        csrf_token = self.tester.fetch_csrf(response)
        with patch.object(browser, 'login_user', side_effect=login_user):
            self.tester.post(
                '/browser/change_password',
                data=json.dumps(dict(
                    password=self.current_password,
                    new_password=self.new_password,
                    new_password_confirm=self.new_password,
                    csrf_token=csrf_token,
                )),
                content_type='application/json',
                follow_redirects=True
            )

        self.assertEqual(relogin, [True])
