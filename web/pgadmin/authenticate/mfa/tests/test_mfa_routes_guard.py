##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Guard test: every /mfa/* route is classified, and each one is protected
the way it is classified.

The MFA routes read or change the registered second factors or send mail on
the user's behalf, so a route added without a login check, or exempted from
CSRF without a reason, is a hole. This test walks the real URL map, so it
fails when a new /mfa route appears that is not listed in EXPECTED below.
Adding the route to EXPECTED forces a decision about its protection.

For each listed route it checks:
  * the CSRF exemption matches the recorded decision, and
  * an unauthenticated request does not get through.
"""

from unittest.mock import patch

import config
from pgadmin.utils.csrf import pgCSRFProtect
from pgadmin.utils.route import BaseTestGenerator

# endpoint -> how it is protected.
#   csrf_exempt: whether the view is exempt from CSRF, and why.
#   unauth: what an unauthenticated request must do.
#       'rejected'  -> redirect to login, or 401/403, never 200
#       'no_change' -> answers 200 with a "session expired" page, but must
#                      not change anything (checked by the scenario)
#   probe: the first thing the view body does once it is allowed to run. An
#       unauthenticated request must never reach it. Checking the status
#       alone is not enough: with the login check removed the request can
#       still be refused, by a later error inside the view, and the test
#       would pass for the wrong reason.
EXPECTED = {
    'mfa.validate': dict(
        method='GET', csrf_exempt=True, unauth='rejected',
        probe='pgadmin.authenticate.mfa.views.user_supported_mfa_methods',
        # pgAdmin checks GET requests too, and a browser can't add the token
        # header when it is redirected here after the login, so the view is
        # exempt from the automatic check. The POST that submits the code
        # carries the token in the form, and the view checks it itself.
        reason='exempt for page loads; the view checks the token on POST'),
    'mfa.register': dict(
        method='POST', csrf_exempt=True, unauth='no_change',
        probe='pgadmin.authenticate.mfa.views.mfa_suppored_methods',
        # Same as mfa.validate: opening the page is a plain navigation, and
        # the view checks the token itself on the POSTs that change things.
        reason='exempt for page loads; the view checks the token on POST'),
    'mfa.send_email_code': dict(
        method='POST', csrf_exempt=False, unauth='rejected',
        probe='pgadmin.authenticate.mfa.email.fetch_auth_option',
        reason='CSRF protected; the validate page sends the token header'),
    'mfa.email_js': dict(
        method='GET', csrf_exempt=True, unauth='rejected',
        probe='pgadmin.authenticate.mfa.email.render_template',
        reason='GET only, serves a script and changes nothing'),
}


def _mfa_rules(app):
    return [r for r in app.url_map.iter_rules()
            if r.endpoint.startswith('mfa.') and r.endpoint != 'mfa.static']


def _is_csrf_exempt(app, endpoint):
    view = app.view_functions[endpoint]
    location = '.'.join((view.__module__, view.__name__))
    return location in pgCSRFProtect._exempt_views


class MfaRoutesAreClassifiedTestCase(BaseTestGenerator):
    """Every /mfa route must be listed in EXPECTED."""

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest(
                'The /mfa routes are only registered in server mode.')

    def runTest(self):
        found = {r.endpoint for r in _mfa_rules(self.app)}
        missing = found - set(EXPECTED)
        self.assertFalse(
            missing,
            'New /mfa route(s) {0} are not classified. Add each to EXPECTED '
            'in test_mfa_routes_guard.py with its CSRF decision and how an '
            'unauthenticated request is handled.'.format(sorted(missing)))
        stale = set(EXPECTED) - found
        self.assertFalse(
            stale, 'EXPECTED lists route(s) that no longer exist: '
            '{0}'.format(sorted(stale)))

    def tearDown(self):
        pass


class MfaRouteProtectionTestCase(BaseTestGenerator):
    """Each classified route has the recorded CSRF status, and rejects an
    unauthenticated request."""

    scenarios = [(endpoint, dict(endpoint=endpoint, expected=expected))
                 for endpoint, expected in sorted(EXPECTED.items())]

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest(
                'The login decorators are only exercisable in server mode; '
                'desktop mode auto-authenticates every request.')

    def runTest(self):
        self.assertEqual(
            _is_csrf_exempt(self.app, self.endpoint),
            self.expected['csrf_exempt'],
            '{0}: CSRF exemption changed from the recorded decision ({1}). '
            'If this is intended, update EXPECTED with the new reason.'
            .format(self.endpoint, self.expected['reason']))

        rule = next(r for r in _mfa_rules(self.app)
                    if r.endpoint == self.endpoint)
        client = self.app.test_client()
        client.setApp(self.app)
        # Send a valid CSRF token. Without one a POST is refused by the CSRF
        # check (a 401) before the login check runs, so the test would pass
        # even with the login check removed.
        client.csrf_token = client.generate_csrf_token()
        method = self.expected['method'].lower()

        with patch('pgadmin.authenticate.mfa.views.mfa_delete') as deleted, \
                patch(self.expected['probe']) as probe:
            response = getattr(client, method)(
                rule.rule, data={'email': 'DELETE', 'dummy': 'DELETE'},
                follow_redirects=False)

        # The view body must not have run for an unauthenticated request.
        self.assertFalse(
            probe.called,
            '{0}: the view body ran for an unauthenticated request (it '
            'reached {1}). The login check is missing or ineffective.'
            .format(self.endpoint, self.expected['probe']))
        deleted.assert_not_called()

        if self.expected['unauth'] == 'rejected':
            self.assertIn(
                response.status_code, (301, 302, 401, 403),
                '{0}: an unauthenticated request must be rejected; got {1}.'
                .format(self.endpoint, response.status_code))

    def tearDown(self):
        pass


class MfaCsrfIsEnforcedTestCase(BaseTestGenerator):
    """CSRF behaves the way a browser needs it to, on the two pages that
    have a form: opening the page works with NO CSRF header, and a POST is
    refused without a token and let through with one.

    pgAdmin checks GET requests for a CSRF token too, but a browser can't
    add the header when it follows a redirect or opens a page, so the pages
    are exempt from the automatic check. The test client adds the header to
    every request by default, which hides that, so this test turns the
    header off for the page load to behave like a browser.
    """

    scenarios = [
        ('mfa.validate', dict(endpoint='mfa.validate')),
        ('mfa.register', dict(endpoint='mfa.register')),
    ]

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest(
                'CSRF and login are only exercisable in server mode.')

    def runTest(self):
        with self.app.test_request_context():
            import flask
            url = flask.url_for(self.endpoint)

        saved_token = self.tester.csrf_token
        try:
            # A page load, as the browser sends it: no CSRF header. It must
            # not be refused for a missing token.
            self.tester.csrf_token = None
            response = self.tester.get(url, follow_redirects=False)
            self.assertNotIn(
                b'CSRF', response.data,
                '{0}: a plain page load was refused for a missing CSRF '
                'token, which would break the page for every user.'
                .format(self.endpoint))

            # A POST without a token is refused before the view acts.
            response = self.tester.post(url, data={}, follow_redirects=False)
            self.assertEqual(response.status_code, 401)
            self.assertIn(b'CSRF', response.data)

            # A POST with a valid token reaches the view.
            self.tester.csrf_token = saved_token
            response = self.tester.post(url, data={}, follow_redirects=False)
            self.assertNotIn(b'CSRF', response.data)
        finally:
            self.tester.csrf_token = saved_token

    def tearDown(self):
        pass
