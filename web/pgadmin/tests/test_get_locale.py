##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Verify that the Babel locale_selector registered in create_app() reads
the selected UI language back from the session and cookie on requests that
don't include the 'language' form field (issue #10347).
"""

import config
from pgadmin.utils.route import BaseTestGenerator


class GetLocaleTestCase(BaseTestGenerator):
    """Exercises pgadmin.__init__.create_app()'s get_locale() directly via
    the Babel extension, bypassing the need for a database connection.
    """

    # No server interaction needed, so skip BaseTestGenerator.setUp's
    # connect_server().
    def setUp(self):
        self._orig_server_mode = config.SERVER_MODE
        self._orig_default = getattr(config, 'DEFAULT_LANGUAGE', None)
        config.SERVER_MODE = True
        # With no default, an unknown value falls through to 'en'.
        config.DEFAULT_LANGUAGE = None

    def tearDown(self):
        config.SERVER_MODE = self._orig_server_mode
        config.DEFAULT_LANGUAGE = self._orig_default

    def _get_locale(self):
        return self.app.extensions['babel'].locale_selector()

    def runTest(self):
        from flask import session
        from werkzeug.http import parse_cookie
        cookie_name = self.app.config['SESSION_COOKIE_NAME']

        # The 'language' form field sets the language for this request and
        # must persist it to the session. Save the session through the app's
        # real session interface to get the cookie a browser would send back.
        with self.app.test_request_context(
                '/', method='POST', data={'language': 'fr'}):
            self.assertEqual(self._get_locale(), 'fr')
            # Marked as picked, so the login page keeps posting it if the
            # login fails and the page comes back.
            self.assertTrue(session.get('PGADMIN_LANGUAGE_PICKED'))
            response = self.app.response_class()
            self.app.session_interface.save_session(
                self.app, session, response)

        session_cookie = None
        for header in response.headers.getlist('Set-Cookie'):
            value = parse_cookie(header).get(cookie_name)
            if value:
                session_cookie = value
        self.assertIsNotNone(session_cookie)

        # A later request with no 'language' field, carrying only the
        # session cookie, must restore the language from the saved session.
        with self.app.test_request_context(
                '/', headers={'Cookie': '%s=%s' % (cookie_name,
                                                   session_cookie)}):
            self.assertEqual(self._get_locale(), 'fr')

        # With no session value, the PGADMIN_LANGUAGE cookie must be read.
        with self.app.test_request_context(
                '/', headers={'Cookie': 'PGADMIN_LANGUAGE=it'}):
            self.assertEqual(self._get_locale(), 'it')

        # Values that aren't a key of config.LANGUAGES must be skipped and
        # must never be stored in the session, since flask-babel raises on
        # unknown locales and a stored bad value would then break every
        # later request.
        with self.app.test_request_context(
                '/', headers={'Cookie': 'PGADMIN_LANGUAGE=xx'}):
            self.assertEqual(self._get_locale(), 'en')
            self.assertNotIn('PGADMIN_LANGUAGE', session)

        with self.app.test_request_context(
                '/', method='POST', data={'language': 'xx'}):
            self.assertEqual(self._get_locale(), 'en')
            self.assertNotIn('PGADMIN_LANGUAGE', session)
            self.assertNotIn('PGADMIN_LANGUAGE_PICKED', session)

        # Once signed in, a later lookup in the sign-in request must not
        # mark the language as picked again after register_language()
        # cleared the mark.
        from unittest.mock import MagicMock, patch
        with self.app.test_request_context(
                '/', method='POST', data={'language': 'fr'}), \
                patch('flask_login.utils._get_user',
                      return_value=MagicMock(is_authenticated=True)):
            self.assertEqual(self._get_locale(), 'fr')
            self.assertEqual(session.get('PGADMIN_LANGUAGE'), 'fr')
            self.assertNotIn('PGADMIN_LANGUAGE_PICKED', session)

        with self.app.test_request_context(
                '/', method='POST', data={'language': '<script>'}):
            self.assertEqual(self._get_locale(), 'en')
            self.assertNotIn('PGADMIN_LANGUAGE', session)

        # A session that already holds a bad value (for example one written
        # before this validation existed) must not be trusted either.
        with self.app.test_request_context('/'):
            session['PGADMIN_LANGUAGE'] = 'xx'
            self.assertEqual(self._get_locale(), 'en')

        # Go through flask-babel's own get_locale(), which passes whatever
        # the selector returns to Locale.parse(): an unknown language in the
        # form, and a planted cookie, must not raise. This is deliberately
        # not a request to a real page, since the app may have been created
        # in desktop mode (as CI does) and page templates then differ from
        # the server mode this test switches on.
        from flask_babel import get_locale as babel_get_locale
        with self.app.test_request_context(
                '/', method='POST', data={'language': 'xx'}):
            self.assertEqual(str(babel_get_locale()), 'en')
        with self.app.test_request_context(
                '/', headers={'Cookie': 'PGADMIN_LANGUAGE=xx'}):
            self.assertEqual(str(babel_get_locale()), 'en')


class GetLocaleDefaultTestCase(BaseTestGenerator):
    """With no language chosen by the user, get_locale() uses
    config.DEFAULT_LANGUAGE, then the browser's Accept-Language, then
    English (issue #5692).
    """

    def setUp(self):
        self._orig_server_mode = config.SERVER_MODE
        self._orig_default = getattr(config, 'DEFAULT_LANGUAGE', None)
        config.SERVER_MODE = True

    def tearDown(self):
        config.SERVER_MODE = self._orig_server_mode
        config.DEFAULT_LANGUAGE = self._orig_default

    def _locale(self, default, **kwargs):
        config.DEFAULT_LANGUAGE = default
        with self.app.test_request_context('/', **kwargs):
            return self.app.extensions['babel'].locale_selector()

    def runTest(self):
        from flask import session

        def accept(value, **extra):
            return {'Accept-Language': value, **extra}

        # No DEFAULT_LANGUAGE: the browser decides.
        self.assertEqual(
            self._locale(None, headers=accept('fr-FR,fr;q=0.9')), 'fr')
        self.assertEqual(
            self._locale(None, headers=accept('zh-TW')), 'zh_Hant_TW')
        self.assertEqual(self._locale(None, headers=accept('xx')), 'en')
        self.assertEqual(self._locale(None), 'en')
        # q=0 means the browser does not accept that language.
        self.assertEqual(self._locale(None, headers=accept('fr;q=0')), 'en')
        self.assertEqual(
            self._locale(None, headers=accept('xx,fr;q=0')), 'en')

        # DEFAULT_LANGUAGE beats the browser, but not the user's choice.
        self.assertEqual(self._locale('de', headers=accept('fr')), 'de')
        self.assertEqual(
            self._locale('de', headers=accept(
                'fr', Cookie='PGADMIN_LANGUAGE=it')), 'it')
        self.assertEqual(
            self._locale('de', method='POST', data={'language': 'ja'},
                         headers=accept('fr')), 'ja')

        # A DEFAULT_LANGUAGE pgAdmin doesn't ship is ignored.
        self.assertEqual(self._locale('fr_FR', headers=accept('it')), 'it')

        # A cookie, session or form value pgAdmin doesn't ship (say, one
        # the admin removed from LANGUAGES) falls through to the next step
        # rather than straight to English.
        self.assertEqual(
            self._locale('de', headers={'Cookie': 'PGADMIN_LANGUAGE=xx'}),
            'de')
        self.assertEqual(
            self._locale(None, headers=accept(
                'fr', Cookie='PGADMIN_LANGUAGE=xx')), 'fr')
        config.DEFAULT_LANGUAGE = 'de'
        with self.app.test_request_context('/'):
            session['PGADMIN_LANGUAGE'] = 'xx'
            self.assertEqual(
                self.app.extensions['babel'].locale_selector(), 'de')
        with self.app.test_request_context(
                '/', method='POST', data={'language': 'xx'}):
            self.assertEqual(
                self.app.extensions['babel'].locale_selector(), 'de')
            self.assertNotIn('PGADMIN_LANGUAGE', session)

        # Through flask-babel, a bad setting and header must not raise.
        from flask_babel import get_locale as babel_get_locale
        config.DEFAULT_LANGUAGE = 'French'
        with self.app.test_request_context('/', headers=accept('xx')):
            self.assertEqual(str(babel_get_locale()), 'en')

        # The login page's dropdown reads the same language.
        config.DEFAULT_LANGUAGE = 'de'
        with self.app.test_request_context('/', headers=accept('fr')):
            self.assertEqual(
                self.app.jinja_env.from_string(
                    '{{ ui_language() }}').render(), 'de')

        # The page's lang attribute names the language it is shown in.
        from flask import render_template
        config.DEFAULT_LANGUAGE = None
        with self.app.test_request_context(
                '/', headers=accept('fr')):
            self.assertIn('<html lang="fr">',
                          render_template('base.html'))
        # lang takes a BCP 47 tag, not the underscore key.
        with self.app.test_request_context(
                '/', headers=accept('zh-TW')):
            self.assertIn('<html lang="zh-Hant-TW">',
                          render_template('base.html'))

        # Desktop mode: a saved preference wins, else DEFAULT_LANGUAGE.
        from unittest.mock import patch
        from pgadmin import Preferences
        config.SERVER_MODE = False
        with patch.object(Preferences, 'raw_value', return_value=None):
            self.assertEqual(self._locale('de'), 'de')
        with patch.object(Preferences, 'raw_value', return_value='it'):
            self.assertEqual(self._locale('de'), 'it')


class RegisterLanguageTestCase(BaseTestGenerator):
    """A sign-in that doesn't post the login form's language (Kerberos,
    OAuth2 auto-login) keeps the language the login page was shown in,
    unless the user already saved one (issue #5692).
    """

    def setUp(self):
        self._orig_server_mode = config.SERVER_MODE
        self._orig_default = getattr(config, 'DEFAULT_LANGUAGE', None)
        config.SERVER_MODE = True
        config.DEFAULT_LANGUAGE = None

    def tearDown(self):
        config.SERVER_MODE = self._orig_server_mode
        config.DEFAULT_LANGUAGE = self._orig_default

    def _sign_in(self, stored, oauth2_language=None, stale_language=None,
                 relogin=False, session_values=None, **kwargs):
        # Call this hook alone: the other user_logged_in receivers need a
        # real user and write to the configuration database.
        from unittest.mock import MagicMock, patch
        from flask import g, session
        from flask_login import user_logged_in
        from pgadmin import Preferences
        hook = next(r for r in user_logged_in.receivers_for(self.app)
                    if getattr(r, '__name__', '') == 'register_language')
        module = MagicMock()
        # login_user() sets the user before sending user_logged_in.
        with patch.object(Preferences, 'raw_value', return_value=stored), \
                patch.object(Preferences, 'module', return_value=module), \
                patch('flask_login.utils._get_user',
                      return_value=MagicMock(is_authenticated=True)), \
                self.app.test_request_context('/', **kwargs):
            if oauth2_language:
                g.oauth2_login_language = oauth2_language
            if stale_language:
                session['oauth2_login_language'] = stale_language
            if relogin:
                g.relogin = True
            session.update(session_values or {})
            hook(self.app, user=MagicMock(id=1))
            self.session = dict(session)
        return module.preference.return_value.set

    def runTest(self):
        french = {'Accept-Language': 'fr'}

        self._sign_in(None, headers=french).assert_called_once_with('fr')
        self._sign_in('it', headers=french).assert_not_called()
        self._sign_in('it', method='POST', data={'language': 'ja'},
                      headers=french).assert_called_once_with('ja')
        # The hook's own locale lookup must not mark it picked again.
        self.assertNotIn('PGADMIN_LANGUAGE_PICKED', self.session)
        # An unknown form value is never stored; the page fell through to
        # the browser's French, so French is what gets kept.
        self._sign_in(None, method='POST', data={'language': 'xx'},
                      headers=french).assert_called_once_with('fr')

        # The OAuth2 callback hands over the language posted with the
        # button; it is saved like a form login's.
        self._sign_in('it', oauth2_language='ja', headers=french,
                      session_values={'PGADMIN_LANGUAGE': 'it'}
                      ).assert_called_once_with('ja')
        # The first page after sign-in shows the language just saved.
        self.assertEqual(self.session.get('PGADMIN_LANGUAGE'), 'ja')
        self._sign_in(None, oauth2_language='xx',
                      headers=french).assert_called_once_with('fr')
        # A password change signs the user in again; it saves nothing.
        self._sign_in(None, relogin=True,
                      headers=french).assert_not_called()
        # A kept language is shown from the first page after sign-in, not
        # the one the login page used; the login page's mark is cleared.
        self._sign_in('it', headers=french, session_values={
            'PGADMIN_LANGUAGE': 'fr', 'PGADMIN_LANGUAGE_PICKED': True})
        self.assertEqual(self.session.get('PGADMIN_LANGUAGE'), 'it')
        self.assertNotIn('PGADMIN_LANGUAGE_PICKED', self.session)
        # A re-login leaves the session's language alone.
        self._sign_in('it', relogin=True, headers=french,
                      session_values={'PGADMIN_LANGUAGE': 'fr'})
        self.assertEqual(self.session.get('PGADMIN_LANGUAGE'), 'fr')
        # A bad form value posted to the callback does not hide it.
        self._sign_in('it', oauth2_language='ja', method='POST',
                      data={'language': 'xx'},
                      headers=french).assert_called_once_with('ja')
        # An abandoned OAuth2 attempt's choice is not used by another
        # sign-in without the form, such as Kerberos.
        self._sign_in('it', stale_language='ja',
                      headers=french).assert_not_called()

        # Desktop mode has no login page, so there is no shown language to
        # keep; saving one would pin the preference to DEFAULT_LANGUAGE.
        config.SERVER_MODE = False
        self._sign_in(None, headers=french).assert_not_called()
