##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A blueprint module implementing the Authentication."""

import config
import copy
import functools
from threading import Lock

from flask import current_app, flash, Response, request, url_for, \
    session, redirect, render_template
from flask_babel import gettext
from flask_security.views import _security, _ctx
from flask_security.utils import logout_user, config_value

from flask_login import current_user
from flask_socketio import disconnect, ConnectionRefusedError

from pgadmin.model import db
from pgadmin.utils.constants import KERBEROS, INTERNAL, OAUTH2, LDAP,\
    WEBSERVER, MessageType
import pgadmin.utils as pga_utils
from pgadmin.authenticate.registry import AuthSourceRegistry

MODULE_NAME = 'authenticate'
auth_obj = None

_URL_WITH_NEXT_PARAM = "{0}?next={1}"


class AuthLocker:
    """Implementing lock while authentication."""
    lock = Lock()

    def __enter__(self):
        self.lock.acquire()
        return self

    def __exit__(self, type, value, traceback):
        if self.lock.locked():
            self.lock.release()


def get_logout_url() -> str:
    """
    Returns the logout url based on the current authentication method.

    Returns:
        str: logout url
    """
    BROWSER_INDEX = 'browser.index'
    if config.SERVER_MODE and\
            session['auth_source_manager']['current_source'] == \
            KERBEROS:
        return _URL_WITH_NEXT_PARAM.format(url_for(
            'kerberos.logout'), url_for(BROWSER_INDEX))
    elif config.SERVER_MODE and\
            session['auth_source_manager']['current_source'] == \
            OAUTH2:
        return _URL_WITH_NEXT_PARAM.format(url_for(
            'oauth2.logout'), url_for(BROWSER_INDEX))

    return _URL_WITH_NEXT_PARAM.format(
        url_for('security.logout'), url_for(BROWSER_INDEX))


def _refuse_unauthenticated_socket():
    """
    Refuse a Socket.IO request unless the user is logged in and, when MFA is
    enabled, the session has also passed the second factor. Socket.IO
    handlers do not go through pga_login_required, so a session still waiting
    on its second factor would otherwise be treated as fully logged in.
    """
    import pgadmin.authenticate.mfa.utils as mfa_utils

    if not current_user.is_authenticated or \
            not mfa_utils.is_mfa_satisfied():
        disconnect()
        raise ConnectionRefusedError("Unauthorised !")


def socket_login_required(f):
    @functools.wraps(f)
    def wrapped(*args, **kwargs):
        _refuse_unauthenticated_socket()
        return f(*args, **kwargs)
    return wrapped


def socket_permissions_required(*fsperms):
    """Socket.IO equivalent of flask_security's permissions_required.

    Refuses the event unless the current user is authenticated (including
    the second factor when MFA is enabled) and holds
    all of the named pgAdmin permissions (via their roles). This mirrors
    the HTTP @permissions_required decorator so that Socket.IO handlers
    enforce the same tool-level RBAC as the routes: an authenticated user
    must not be able to reach a sensitive handler (e.g. the schema diff
    comparison or the PSQL pseudo-terminal) for a tool whose permission
    they have been denied.

    has_permission() is used in preference to flask_principal's
    Permission().can() because it reads the user's roles directly and
    does not depend on the principal identity having been loaded onto the
    socket request context; it also honours pgAdmin's Administrator
    bypass (see CustomUserMixin).
    """
    def wrapper(f):
        @functools.wraps(f)
        def wrapped(*args, **kwargs):
            _refuse_unauthenticated_socket()

            for fsperm in fsperms:
                if not current_user.has_permission(fsperm):
                    disconnect()
                    raise ConnectionRefusedError("Forbidden !")

            return f(*args, **kwargs)
        return wrapped
    return wrapper


class AuthenticateModule(pga_utils.PgAdminModule):
    def get_exposed_url_endpoints(self):
        return ['authenticate.login']


blueprint = AuthenticateModule(MODULE_NAME, __name__, static_url_path='')


@blueprint.route('/login', endpoint='login', methods=['GET', 'POST'])
def login():
    """
    Entry point for all the authentication sources.
    The user input will be validated and authenticated.
    """
    with AuthLocker():
        return _login()


def _locked_message():
    return gettext('Your account is locked. Please contact the '
                   'Administrator.')


def _locked_or_failed_message():
    return gettext('Incorrect username or password. If you sign in with a '
                   'pgAdmin account, it may be locked; please contact the '
                   'Administrator.')


def _count_failed_login(user):
    """Count a failed login against the internal account user, and return
    the warning about the attempts left, or that the account is now
    locked, if there is a limit."""
    if config.MAX_LOGIN_ATTEMPTS <= 0:
        return None
    user.login_attempts += 1
    # Lock now rather than at the next login: User.is_active depends on it.
    user.locked = user.login_attempts >= config.MAX_LOGIN_ATTEMPTS > 0
    db.session.commit()
    if user.locked:
        return _locked_message()
    left_attempts = config.MAX_LOGIN_ATTEMPTS - user.login_attempts
    if left_attempts > 1:
        return gettext('{0} more attempts remaining.').format(left_attempts)
    return gettext('{0} more attempt remaining.').format(left_attempts)


def _refuse_locked_account():
    flash(_locked_message(), MessageType.WARNING)
    logout_user()
    return redirect(pga_utils.get_safe_post_logout_redirect())


def _login():
    """
    Internal authentication process locked by a mutex.
    """
    form = _security.forms.get('login_form').cls(request.form)
    if OAUTH2 in config.AUTHENTICATION_SOURCES \
            and 'oauth2_button' in request.form:
        # Sending empty form as oauth2 does not require form attribute
        auth_obj = AuthSourceManager({}, copy.deepcopy(
            config.AUTHENTICATION_SOURCES))
        # Persist only the OAuth2 provider selection across the redirect.
        # The auth-source instance lives on current_app's registry so we
        # re-look-up rather than persist a live class instance in session.
        session['oauth2_current_client'] = request.form.get('oauth2_button')
        # The callback has no form; it hands this to register_language().
        session['oauth2_login_language'] = request.form.get('language')
    else:
        auth_obj = AuthSourceManager(form, copy.deepcopy(
            config.AUTHENTICATION_SOURCES))

    # An authenticated user keeps their current source until the new login
    # succeeds: every request reads it, and None would break them.
    if not current_user.is_authenticated:
        session['auth_source_manager'] = None

    # The internal account whose password Flask-Security checks: it is
    # looked up the same way, by email and ignoring case.
    user = _security.datastore.find_user(case_insensitive=True,
                                         email=form.data['email'])
    if user is not None and user.auth_source != INTERNAL:
        user = None

    internal_locked = False
    if user:
        if user.login_attempts >= config.MAX_LOGIN_ATTEMPTS > 0:
            user.locked = True
        else:
            user.locked = False
        db.session.commit()

        # The lock is that of the internal account: it only stops internal
        # authentication, not a user of another source with the same name,
        # whom anyone could otherwise lock out with wrong passwords. Those
        # sources only ever log in an account of their own.
        if user.locked and INTERNAL in auth_obj.auth_sources:
            auth_obj.auth_sources.remove(INTERNAL)
            current_app.logger.info(
                'Internal authentication skipped for %s: the account is '
                'locked.', user.email)
            internal_locked = True
            # Internal authentication is not tried, so nothing is counted.
            user = None
            if not auth_obj.auth_sources:
                return _refuse_locked_account()

    # Without internal authentication, the login says nothing about the
    # internal account's password: count nothing against it.
    if INTERNAL not in auth_obj.auth_sources:
        user = None

    # Validate the user
    if not auth_obj.validate():
        for field in form.errors:
            flash_login_attempt_error = None
            if user and field in config.LOGIN_ATTEMPT_FIELDS:
                flash_login_attempt_error = _count_failed_login(user)
            for error in form.errors[field]:
                if flash_login_attempt_error:
                    error = '{0} {1}'.format(error,
                                             flash_login_attempt_error)
                    flash_login_attempt_error = None
                flash(error, MessageType.WARNING)

        return redirect(pga_utils.get_safe_post_logout_redirect())

    # Authenticate the user
    status, msg = auth_obj.authenticate()
    if status:
        # Login the user
        status, msg = auth_obj.login()
        current_auth_obj = auth_obj.as_dict()

        if not status:
            if current_auth_obj['current_source'] == \
                    KERBEROS:
                return redirect('{0}?next={1}'.format(url_for(
                    'kerberos.login'), url_for('browser.index')))

            flash(msg, MessageType.ERROR)
            return redirect(pga_utils.get_safe_post_logout_redirect())

        session['auth_source_manager'] = current_auth_obj

        # user is the internal account looked up above; only an internal
        # login proves its password, so only that resets its failed attempts.
        if user and current_auth_obj['current_source'] == INTERNAL:
            user.login_attempts = 0
        db.session.commit()

        session.pop('oauth2_current_client', None)
        session.pop('oauth2_login_language', None)
        return redirect(pga_utils.get_safe_post_login_redirect())

    elif isinstance(msg, Response):
        return msg
    elif 'oauth2_button' in request.form and not isinstance(msg, str):
        return msg
    session.pop('oauth2_current_client', None)
    session.pop('oauth2_login_language', None)
    # The typed password is never checked against the locked internal
    # account, and the message is the same whatever it is: telling the
    # owner of the password that the account is locked would let anyone
    # guess its password, uncounted.
    if internal_locked:
        msg = _locked_or_failed_message()
    # No source authenticated the user. With a source other than internal
    # listed, the form passed validation above whatever the internal
    # password, so the failed login has not been counted yet.
    if user:
        attempts_msg = _count_failed_login(user)
        if attempts_msg:
            msg = '{0} {1}'.format(msg, attempts_msg) if msg \
                else attempts_msg
    flash(msg, MessageType.ERROR)
    form_class = _security.forms.get('login_form').cls
    form = form_class()

    return _security.render_template(
        config_value('LOGIN_USER_TEMPLATE'),
        login_user_form=form, **_ctx('login'))


class AuthSourceManager:
    """This class will manage all the authentication sources.
     """

    def __init__(self, form, sources):
        self.form = form
        self.auth_sources = sources
        self.source = None
        self.source_friendly_name = INTERNAL
        self.current_source = INTERNAL
        self.update_auth_sources()

    def as_dict(self):
        """
        Returns the dictionary object representing this object.
        """

        res = dict()
        res['source_friendly_name'] = self.source_friendly_name
        res['auth_sources'] = self.auth_sources
        res['current_source'] = self.current_source

        return res

    def update_auth_sources(self):
        # Only mutate the ordered list of auth sources when the login form
        # selects an auth method: with a button, or by typing a password.
        #
        # Without this guard, a plain internal login POST (email/password) can
        # incorrectly drop INTERNAL/LDAP and try OAUTH2 first, which then fails
        # because no oauth2 provider button was provided.
        if request.method != 'POST':
            return

        # The OAuth2 buttons are in the login form, so they post whatever
        # password was typed in it: the button decides.
        if 'oauth2_button' in request.form:
            if INTERNAL in self.auth_sources:
                self.auth_sources.remove(INTERNAL)
            if LDAP in self.auth_sources:
                self.auth_sources.remove(LDAP)
            return

        # A password is checked by internal or LDAP authentication only: a
        # Kerberos or Webserver login posts none. Kerberos would otherwise
        # answer a wrong password with its negotiate challenge before the
        # failed login is counted against the internal account, and
        # Webserver authentication would log in whoever the web server
        # says the user is, letting a user with a Webserver identity guess
        # another user's internal password, uncounted.
        if 'internal_button' in request.form or \
                request.form.get('password'):
            for auth_src in [KERBEROS, OAUTH2, WEBSERVER]:
                if auth_src in self.auth_sources:
                    self.auth_sources.remove(auth_src)
            return

    def set_current_source(self, source):
        self.current_source = source

    @property
    def get_current_source(self):
        return self.current_source

    def set_source(self, source):
        self.source = source

    @property
    def get_source(self):
        return self.source

    def set_source_friendly_name(self, name):
        self.source_friendly_name = name

    @property
    def get_source_friendly_name(self):
        return self.source_friendly_name

    def validate(self):
        """Validate through all the sources."""
        err_msg = None
        for src in self.auth_sources:
            source = get_auth_sources(src)
            status, err_msg = source.validate(self.form)
            if status:
                return True
        if err_msg:
            flash(err_msg, MessageType.WARNING)
        return False

    def authenticate(self):
        """Authenticate through all the sources."""
        status = False
        msg = None
        for src in self.auth_sources:
            source = get_auth_sources(src)
            self.set_source(source)
            current_app.logger.debug(
                "Authentication initiated via source: %s" %
                source.get_source_name())

            status, msg = source.authenticate(self.form)

            if status:
                self.set_current_source(source.get_source_name())
                if msg is not None and 'username' in msg:
                    self.form._fields['email'].data = msg['username']
                return status, msg
            else:
                current_app.logger.debug(
                    "Authentication initiated via source: %s is failed." %
                    source.get_source_name())
        return status, msg

    def login(self):
        status, msg = self.source.login(self.form)
        if status:
            self.set_source_friendly_name(self.source.get_friendly_name())
            current_app.logger.debug(
                "Authentication and Login successfully done via source : %s" %
                self.source.get_source_name())

            # Set the login, logout view as per source  if available
            current_app.login_manager.login_view = getattr(
                self.source, 'LOGIN_VIEW', 'security.login')
            current_app.login_manager.logout_view = getattr(
                self.source, 'LOGOUT_VIEW', 'security.logout')

        return status, msg


def get_auth_sources(type):
    """Get the authenticated source object from the registry"""

    auth_sources = getattr(current_app, '_pgadmin_auth_sources', None)

    if auth_sources is None or not isinstance(auth_sources, dict):
        auth_sources = dict()

    if type in auth_sources:
        return auth_sources[type]

    auth_source = AuthSourceRegistry.get(type)

    if auth_source is not None:
        auth_sources[type] = auth_source
        setattr(current_app, '_pgadmin_auth_sources', auth_sources)

    return auth_source


def init_app(app):
    auth_sources = dict()

    setattr(app, '_pgadmin_auth_sources', auth_sources)
    AuthSourceRegistry.load_modules(app)

    return auth_sources
