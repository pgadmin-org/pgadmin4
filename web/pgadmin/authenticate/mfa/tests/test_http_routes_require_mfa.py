##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Every HTTP route must ask for the second factor, or be on an allow-list.

A session that has passed the password but not the second factor must not
reach any route that acts for the user. Individual routes have missed the
check before (the user management and master password routes, the PGD
replication routes, and then the whole object browser, because the check was
never on the NodeView base class), and a test that names those routes cannot
find the next one.

This test walks the whole URL map instead. It logs in as an administrator
who has an MFA method registered but has not passed it, requests every route
once, and expects each to send the session to the MFA pages. A route that
answers in any other way fails the test unless it is in ALLOWED, with the
reason it may be reached before the second factor. A route added later
without the check therefore fails here.

The user is an administrator so that the role and permission checks, which
run before the MFA check on some routes, do not hide a missing MFA check.

Skipped in desktop mode, where every request is authenticated as the desktop
user and MFA does not apply.
"""

import re
import sqlite3
from unittest.mock import patch

import config
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils.test_utils import create_user, \
    login_using_user_account

# Endpoints that may be reached before the second factor is passed, each with
# the reason. An entry that matches no route fails the test, so the list
# cannot go stale.
_LOGIN = 'starts a login, so it runs before any session or second factor'
_LOGOUT = 'ends the session; it needs no second factor and is not a way in'
ALLOWED = {
    'static': 'static files (scripts, styles, images) must load for the '
              'login and MFA pages themselves',
    'authenticate.login': _LOGIN,
    'security.login': _LOGIN,
    'kerberos.login': _LOGIN,
    'webserver.login': _LOGIN,
    'oauth2.authorize': _LOGIN,
    'security.logout': _LOGOUT,
    'kerberos.logout': _LOGOUT,
    'webserver.logout': _LOGOUT,
    'oauth2.logout': _LOGOUT,
    'security.forgot_password': 'password reset request, before any login',
    'security.reset_password': 'password reset with an emailed token, '
                               'before any login',
    'browser.forgot_password': 'password reset, for logged out users only '
                               '(anonymous_user_required)',
    'browser.reset_password': 'password reset, for logged out users only '
                              '(anonymous_user_required)',
    # The second factor step itself, and the registration page, which checks
    # inside the view rather than with a decorator.
    'mfa.validate': 'is the second factor step',
    'mfa.register': 'checks inside the view, not with a decorator; the check '
                    'on POST comes with the MFA registration change and is '
                    'tested there (test_mfa_routes_guard)',
    # Pages and scripts that the login page loads before any session exists.
    'browser.exposed_urls': 'endpoints.js, loaded by the login page',
    'browser.messages_js': 'messages.js, loaded by the login page',
    'tools.translations': 'translations.js, loaded by the login page',
    'redirects.favicon': 'redirects to the icon file',
    # Return nothing that belongs to a user.
    'tools.index': 'refuses direct requests',
    'tools.initialize': 'returns an empty object',
    'user_management.auth_sources': 'returns the fixed list of auth source '
                                    'names',
    'misc.index': 'returns an empty string',
    'misc.ping': 'health check that returns PING',
    'misc.shutdown': 'returns an empty string in server mode (in desktop '
                     'mode it is how the app stops its own server)',
    'misc.auto_update': 'desktop update check, uses only its own URL '
                        'parameters',
    'misc.cleanup': 'triggers connection housekeeping, no user data in or '
                    'out',
    'misc.log_heartbeat': 'heartbeat bookkeeping kept per session id, so a '
                          'session only touches its own',
    'misc.stop_heartbeat': 'heartbeat bookkeeping kept per session id, so a '
                           'session only touches its own',
    'misc.get_heartbeat': 'heartbeat bookkeeping kept per session id, so a '
                          'session only reads its own',
    'browser.check_corrupted_db_file': 'reports the backup path of a '
                                       'corrupted configuration database '
                                       'once; not tied to a user, needs no '
                                       'login',
    # Flask-Security's own pages: a GET only renders a form, and
    # refuse_flask_security_forms() answers any submission with 405.
    'security.verify': 'GET renders a page; submissions are refused (405)',
    'security.change_password': 'GET renders a page; submissions are '
                                'refused (405); the real change is '
                                'browser.change_password',
}

# Routes that exist only while the email method is loaded, which depends on
# which other tests have run in the same process. They are part of the second
# factor step (one sends the emailed code, the other serves the script of the
# validation page), so they must work before the factor is passed. Unlike
# ALLOWED, a missing route is not an error.
ALLOWED_IF_PRESENT = {
    'mfa.send_email_code': 'sends the emailed code, a part of the second '
                           'factor step',
    'mfa.email_js': 'script of the email validation step',
}

_MFA_PAGES = ('/mfa/validate', '/mfa/register')
# A route that already enforces MFA, used to prove the walk can tell. If it
# does not redirect to the MFA pages the request never reached the MFA
# check (for example because the CSRF token was refused first), and every
# other result would be meaningless.
# It is not one of the routes any fix in this change added a check to, so
# breaking a fix cannot trip the canary instead of naming the open route.
_CANARY = '/browser/js/utils.js'
_TOKEN = (re.compile(r'csrfToken&#34;:\s*&#34;([^&]+)&#34;'),
          re.compile(r'"csrfToken":\s*"([^"]+)"'))
_ARGUMENT = re.compile(r'<(?:(?P<converter>[^:>(]+)(?:\([^)]*\))?:)?'
                       r'(?P<name>[^>]+)>')
# The walk sends real PUT, POST and DELETE requests, and with a fix reverted
# they run. So the values must name nothing that exists: id 1 is the first
# user, server group and server of the test database, and
# DELETE /user_management/save/1 would delete that user.
_DUMMY = {
    'int': '2147483647',
    'float': '2147483647.0',
    'uuid': 'ffffffff-ffff-ffff-ffff-ffffffffffff',
}
_METHOD_ORDER = ('GET', 'POST', 'PUT', 'DELETE', 'PATCH')


def _url_for_rule(rule):
    """The rule's URL with a dummy value for each argument."""
    return _ARGUMENT.sub(
        lambda m: _DUMMY.get(m.group('converter') or 'string', 'x'),
        rule.rule)


def _methods_for_rule(rule):
    """Every method the rule answers (HEAD and OPTIONS are implicit)."""
    return [method for method in _METHOD_ORDER if method in rule.methods]


def _is_allowed(endpoint):
    return any(endpoint == name or endpoint.endswith('.' + name)
               for name in list(ALLOWED) + list(ALLOWED_IF_PRESENT))


class HttpRoutesRequireMfaTestCase(BaseTestGenerator):
    """No route may be reached by a session that has not passed MFA."""

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest(
                'MFA is only enforced in server mode; desktop mode '
                'authenticates every request as the desktop user.')

        # Other tests change these and do not always restore them. The walk
        # needs MFA on, with a method that is always available.
        for name, value in (('MFA_ENABLED', True),
                            ('MFA_SUPPORTED_METHODS', ['authenticator'])):
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        details = {
            'login_username': 'mfa_route_walk_admin@example.com',
            'login_password': 'adminedb',
        }
        user_id = create_user(details)
        # Registered at once: when setUp fails further down, tearDown does
        # not run, and the user and its MFA row would stay in the test
        # database.
        self.addCleanup(self._remove_user, user_id)

        connection = sqlite3.connect(config.TEST_SQLITE_PATH)
        try:
            role_id = connection.execute(
                "SELECT id FROM role WHERE name = 'Administrator'"
            ).fetchone()[0]
            connection.execute(
                'INSERT INTO roles_users (user_id, role_id) VALUES (?, ?)',
                (user_id, role_id))
            # A registered method the session has not passed.
            connection.execute(
                'INSERT INTO user_mfa (user_id, mfa_auth, options) '
                'VALUES (?, ?, ?)',
                (user_id, 'authenticator', 'JBSWY3DPEHPK3PXP'))
            connection.commit()
        finally:
            connection.close()

        self.client = self.app.test_client()
        self.client.setApp(self.app)
        self.client.test_config_data = details
        login_using_user_account(self.client)

        # The page that a password-only session is sent to carries a CSRF
        # token. Every route is checked for CSRF as well (GET included), so
        # send it, as the browser does, or each request is refused for the
        # missing token before MFA is looked at.
        page = self.client.get('/mfa/validate').get_data(as_text=True)
        token = next((m.group(1) for m in
                      (pattern.search(page) for pattern in _TOKEN) if m),
                     None)
        self.assertIsNotNone(
            token, 'No CSRF token found on the MFA validation page.')
        self.client.csrf_token = token

        self.assertTrue(
            self._canary_redirects_to_mfa(),
            'The route walk cannot tell protected routes from open ones: '
            'the known protected route {0} did not redirect to the MFA '
            'pages.'.format(_CANARY))

    def _canary_redirects_to_mfa(self):
        response = self.client.get(_CANARY, follow_redirects=False)
        return response.status_code == 302 and any(
            page in response.headers.get('Location', '')
            for page in _MFA_PAGES)

    def runTest(self):
        rules = list(self.app.url_map.iter_rules())

        stale = [name for name in ALLOWED
                 if not any(r.endpoint == name or
                            r.endpoint.endswith('.' + name) for r in rules)]
        self.assertFalse(
            stale, 'ALLOWED lists endpoint(s) that no longer exist: '
            '{0}'.format(sorted(stale)))

        unprotected = []
        reasons = {}
        checked = 0
        previous = None
        for rule in rules:
            if _is_allowed(rule.endpoint):
                continue
            for method in _methods_for_rule(rule):
                checked += 1
                response = self.client.open(
                    _url_for_rule(rule), method=method,
                    follow_redirects=False)
                location = response.headers.get('Location', '')
                if response.status_code == 401 and \
                        b'CSRF' in response.get_data() and \
                        not self._canary_redirects_to_mfa():
                    # The session was lost by the request before this one;
                    # this is just the first to notice.
                    culprit = previous or (method, rule.rule, rule.endpoint)
                    self.fail(
                        '{0} {1} ended the session, so every later request '
                        'was refused for its CSRF token and the walk is '
                        'meaningless. If the route is a logout or a login, '
                        'add the endpoint {2!r} to ALLOWED with the reason. '
                        'Otherwise it is open: it ran for a session that '
                        'has not passed the second factor, so put '
                        'pga_login_required on it.'.format(*culprit))
                if response.status_code != 302 or \
                        not any(page in location for page in _MFA_PAGES):
                    unprotected.append(
                        (rule.endpoint, method, rule.rule,
                         response.status_code))
                    reasons.setdefault(
                        (response.status_code,
                         response.get_data(as_text=True)[:90].replace(
                             '\n', ' ')),
                        []).append(rule.rule)
                previous = (method, rule.rule, rule.endpoint)

        self.assertTrue(checked > 1000, 'The route walk found only '
                        '{0} routes; the URL map looks incomplete.'
                        .format(checked))

        by_blueprint = {}
        for endpoint, method, path, status in unprotected:
            blueprint = endpoint.split('.')[0]
            if blueprint.startswith('NODE-'):
                blueprint = 'NODE-* (object browser)'
            by_blueprint.setdefault(blueprint, []).append(
                (endpoint, method, path, status))

        lines = ['  How the routes answered:']
        for (status, body), paths in sorted(
                reasons.items(), key=lambda item: -len(item[1])):
            lines.append('      {0} x {1}  {2!r}'.format(
                len(paths), status, body))
        for blueprint in sorted(by_blueprint):
            items = by_blueprint[blueprint]
            lines.append('  {0}: {1} route(s)'.format(blueprint, len(items)))
            for endpoint, method, path, status in items[:60]:
                lines.append('      {0} {1} -> {2}'.format(
                    method, path, status))

        self.assertEqual(
            unprotected, [],
            '{0} of {1} routes answered a session that has not passed the '
            'second factor. Put pga_login_required on them (on the base '
            'class for class based views), or add the endpoint to ALLOWED '
            'with the reason it needs none:\n{2}'.format(
                len(unprotected), checked, '\n'.join(lines)))

    @staticmethod
    def _remove_user(user_id):
        """Remove the user setUp created, with its roles and MFA rows."""
        connection = sqlite3.connect(config.TEST_SQLITE_PATH)
        try:
            for table in ('user_mfa', 'roles_users'):
                connection.execute(
                    'DELETE FROM {0} WHERE user_id = ?'.format(table),
                    (user_id,))
            connection.execute('DELETE FROM user WHERE id = ?', (user_id,))
            connection.commit()
        finally:
            connection.close()

    def tearDown(self):
        pass
