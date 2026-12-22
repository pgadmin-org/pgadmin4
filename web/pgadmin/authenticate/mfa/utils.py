##############################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##############################################################################
"""Multi-factor Authentication (MFA) utility functions"""

import threading
import time
from collections.abc import Callable
from functools import wraps

from flask import url_for, session, request, redirect
from flask_login.utils import login_url
from flask_security import current_user, login_required

import config
from pgadmin.model import UserMFA, db
from .registry import MultiFactorAuthRegistry


class ValidationException(Exception):
    """
    class: ValidationException
    Base class: Exception

    An exception class for raising validation issue.
    """
    pass


class TooManyAttemptsException(ValidationException):
    """
    class: TooManyAttemptsException
    Base class: ValidationException

    Raised when the user has entered too many invalid codes, and must wait
    before trying again.
    """
    pass


_DEFAULT_MFA_MAX_ATTEMPTS = 5
_DEFAULT_MFA_LOCKOUT_PERIOD = 5 * 60

# The number of consecutive failed MFA validations for each user, when the
# user last tried, and when the user may try again after reaching the limit,
# keyed by user id. It is kept per user rather than per session, as logging
# in again gives a new session, and in memory rather than in the session, as
# concurrent requests with the same session cookie would each see the same
# count. The lock makes the check and update atomic within the process.
#
# Being in memory, the count is lost when pgAdmin restarts, and each pgAdmin
# process keeps its own. A count that has not been added to for
# MFA_LOCKOUT_PERIOD seconds is forgotten, so a few mistyped codes made long
# ago do not count against a user who makes one today.
_mfa_attempts = {}
_mfa_attempts_lock = threading.Lock()


def _config_int(name: str, default: int) -> int:
    """
    Read a positive integer setting from the configuration. Invalid values
    are replaced by the default, and values below 1 are treated as 1, so
    that the limit can never be switched off.
    """
    try:
        value = int(getattr(config, name, default))
    except (TypeError, ValueError):
        value = default
    return max(1, value)


def mfa_start_attempt(user_id) -> None:
    """
    Count an attempt at MFA validation by the user, before the code is
    checked, so that concurrent requests cannot make more attempts than
    allowed. The count is cleared by mfa_attempt_succeeded().

    Once MFA_MAX_ATTEMPTS consecutive attempts have been made, further
    attempts are refused for MFA_LOCKOUT_PERIOD seconds, whatever the code.
    Attempts that were made more than MFA_LOCKOUT_PERIOD seconds before the
    latest one are not counted.

    Args:
        user_id: Id of the user validating the code

    Raises:
        TooManyAttemptsException: Raised when the user must wait before
                                  trying again.
    """
    now = time.time()
    lockout_period = _config_int(
        'MFA_LOCKOUT_PERIOD', _DEFAULT_MFA_LOCKOUT_PERIOD
    )
    with _mfa_attempts_lock:
        # Forget a lock that has ended, and failures that were not followed
        # by another attempt for a whole lockout period.
        for key in [k for k, v in _mfa_attempts.items()
                    if (v['locked_until'] is not None and
                        v['locked_until'] <= now) or
                    (v['locked_until'] is None and
                     now - v['last_attempt'] > lockout_period)]:
            del _mfa_attempts[key]

        entry = _mfa_attempts.setdefault(
            user_id, dict(attempts=0, last_attempt=now, locked_until=None)
        )
        if entry['locked_until'] is not None:
            raise TooManyAttemptsException(
                'Too many failed attempts.'
            )

        entry['attempts'] += 1
        entry['last_attempt'] = now
        if entry['attempts'] >= _config_int(
                'MFA_MAX_ATTEMPTS', _DEFAULT_MFA_MAX_ATTEMPTS):
            entry['locked_until'] = now + lockout_period


def mfa_attempt_succeeded(user_id) -> None:
    """
    Clear the count of failed MFA validations for the user.

    Args:
        user_id: Id of the user who has validated the code
    """
    with _mfa_attempts_lock:
        _mfa_attempts.pop(user_id, None)


def mfa_attempts_exhausted(user_id) -> bool:
    """
    Check whether the user has no MFA validation attempts left, and must
    wait before trying again.

    Args:
        user_id: Id of the user

    Returns:
        bool: True if further attempts will be refused for now
    """
    with _mfa_attempts_lock:
        entry = _mfa_attempts.get(user_id, None)
        return entry is not None and entry['locked_until'] is not None \
            and entry['locked_until'] > time.time()


def segregate_valid_and_invalid_mfa_methods(
    mfa_supported_methods: list
) -> (list, list):
    """
    Segregate the valid and invalid authentication methods from the given
    methods.

    Args:
        mfa_supported_methods (list): List of auth methods

    Returns:
        list, list: Set of valid & invalid auth methods
    """

    invalid_auth_methods = []
    valid_auth_methods = []

    for mfa in mfa_supported_methods:

        # Put invalid MFA method in separate list
        if mfa not in MultiFactorAuthRegistry._registry:
            if mfa not in invalid_auth_methods:
                invalid_auth_methods.append(mfa)
            continue

        # Exclude the duplicate entries
        if mfa in valid_auth_methods:
            continue

        valid_auth_methods.append(mfa)

    return valid_auth_methods, invalid_auth_methods


def mfa_suppored_methods() -> dict:
    """
    Returns the dictionary containing information on all supported methods with
    information about whether they're registered for the current user, or not.

    It returns information in this format:
    {
        <auth_method_name>: {
            "mfa": <MFA Auth Object>,
            "registered": True|False
        },
        ...
    }

    Returns:
        dict: List of all supported MFA methods with the flag for the
              registered with the current user or not.
    """
    supported_mfa_auth_methods = dict()

    for auth_method in config.MFA_SUPPORTED_METHODS:
        registry = MultiFactorAuthRegistry.get(auth_method)
        if not registry.is_available:
            continue
        supported_mfa_auth_methods[registry.name] = {
            "mfa": registry, "registered": False
        }

    auths = UserMFA.query.filter_by(user_id=current_user.id).all()

    for auth in auths:
        if auth.mfa_auth in supported_mfa_auth_methods:
            supported_mfa_auth_methods[auth.mfa_auth]['registered'] = True

    return supported_mfa_auth_methods


def user_supported_mfa_methods():
    """
    Returns the dict for the authentication methods, registered for the
    current user, among the list of supported.

    Returns:
        dict: dict for the auth methods
    """
    auths = UserMFA.query.filter_by(user_id=current_user.id).all()
    res = dict()
    supported_mfa_auth_methods = dict()

    if len(auths) > 0:
        for auth_method in config.MFA_SUPPORTED_METHODS:
            registry = MultiFactorAuthRegistry.get(auth_method)
            if not registry.is_available:
                continue
            supported_mfa_auth_methods[registry.name] = registry

        for auth in auths:
            if auth.mfa_auth in supported_mfa_auth_methods:
                res[auth.mfa_auth] = \
                    supported_mfa_auth_methods[auth.mfa_auth]

    return res


def user_unavailable_mfa_methods() -> list:
    """
    Returns the supported authentication methods, which the current user has
    registered for, but can't be used at present (e.g. email, when email is
    turned off).

    Returns:
        list: Auth method objects
    """
    registered = set(
        auth.mfa_auth
        for auth in UserMFA.query.filter_by(user_id=current_user.id).all()
    )
    res = []

    for auth_method in config.MFA_SUPPORTED_METHODS:
        registry = MultiFactorAuthRegistry.get(auth_method)
        if registry.name in registered and not registry.is_available:
            res.append(registry)

    return res


def user_has_registered_mfa_method() -> bool:
    """
    Returns True if the current user has registered for a method that is
    still in MFA_SUPPORTED_METHODS, whether or not it can be used at present
    (e.g. email registered while email is turned off).

    This is the fail-closed check for the method-change gate: a method that
    is unavailable right now (email with mail off) still protects the
    account, so it keeps counting. But a method that has been dropped from
    MFA_SUPPORTED_METHODS altogether must NOT count -- the user can no longer
    use it or validate with it, so counting it would send every visit to
    /mfa/validate (which does not offer it either) and lock the user out for
    good. Such a stored row is treated as no method, so the user can register
    a currently-supported one.

    Returns:
        bool: Has the current user registered for a still-supported MFA
              method?
    """
    supported_names = set()
    for auth_method in config.MFA_SUPPORTED_METHODS:
        supported_names.add(MultiFactorAuthRegistry.get(auth_method).name)

    return any(
        auth.mfa_auth in supported_names
        for auth in
        UserMFA.query.filter_by(user_id=current_user.id).all()
    )


def is_mfa_session_authenticated() -> bool:
    """
    Checks if this session is authenticated, or not.

    Returns:
        bool: Is this session authenticated?
    """
    return session.get('mfa_authenticated', False) is True


def mfa_enabled(execute_if_enabled, execute_if_disabled) -> None:
    """
    A ternary method to enable calling either of the methods based on the
    configuration for the MFA.

    When MFA is enabled and has a valid supported auth methods,
    'execute_if_enabled' method is executed, otherwise -
    'execute_if_disabled' method is executed.

    Args:
        execute_if_enabled (Callable[[], None]):  Method to executed when MFA
                                                  is enabled.
        execute_if_disabled (Callable[[], None]): Method to be executed when
                                                  MFA is disabled.

    Returns:
        None: Expecting the methods to return None as it will not be consumed.

    NOTE: Removed the typing anotation as it was giving errors.
    """

    is_server_mode = getattr(config, 'SERVER_MODE', False)
    enabled = getattr(config, "MFA_ENABLED", False)
    supported_methods = getattr(config, "MFA_SUPPORTED_METHODS", [])

    if is_server_mode is True and enabled is True and \
            isinstance(supported_methods, list):
        supported_methods, _ = segregate_valid_and_invalid_mfa_methods(
            supported_methods
        )

        if len(supported_methods) > 0:
            return execute_if_enabled()

    return execute_if_disabled()


def mfa_user_force_registration_required(register, not_register) -> None:
    """
    A ternary method to cenable calling either of the methods based on the
    condition force registration is required.

    When force registration is enabled, and the current user has not registered
    for any of the supported authentication method, then the 'register' method
    is executed, otherwise - 'not_register' method is executed.

    The 'register' method is also executed when the user has registered only
    for the methods, which can't be used at present (e.g. email, when email is
    turned off), so that the second factor is not skipped for that user.

    Args:
        register (Callable[[], None])    : Method to be executed when for
                                           registration required and user has
                                           not registered for any auth method.
        not_register (Callable[[], None]): Method to be executed otherwise.

    Returns:
        None: Expecting the methods to return None as it will not be consumed.
    """
    if getattr(config, "MFA_FORCE_REGISTRATION", False) is True or \
            len(user_unavailable_mfa_methods()) > 0:
        return register()

    return not_register()


def mfa_user_registered(registered, not_registered) -> None:
    """
    A ternary method to enable calling either of the methods based on the
    condition - if the user is registed for any of the auth methods.

    When current user is registered for any of the supported auth method, then
    the 'registered' method is executed, otherwise - 'not_registered' method is
    executed.

    Args:
        registered (Callable[[], None])    : Method to be executed when
                                             registered.
        not_registered (Callable[[], None]): Method to be executed when not
                                             registered

    Returns:
        None: Expecting the methods to return None as it will not be consumed.

    NOTE: Removed the typing anotation as it was giving errors.
    """

    return registered() if len(user_supported_mfa_methods()) > 0 else \
        not_registered()


def mfa_session_authenticated(authenticated, unauthenticated):
    """
    A ternary method to enable calling either of the methods based on the
    condition - if the user has already authenticated, or not.

    When current user is already authenticated, then 'authenticated' method is
    executed, otherwise - 'unauthenticated' method is executed.

    Args:
        authenticated (Callable[[], None])  : Method to be executed when
                                              user is authenticated.
        unauthenticated (Callable[[], None]): Method to be executed when the
                                              user is not passed the
                                              authentication.

    Returns:
        None: Expecting the methods to return None as it will not be consumed.

    NOTE: Removed the typing anotation as it was giving errors.
    """
    return authenticated() if session.get('mfa_authenticated', False) is True \
        else unauthenticated()


def mfa_required(wrapped):
    """
    A decorator do decide the next course of action when a page is being
    opened, it will open the appropriate page in case the 2FA is not passed.

    Function executed
        |
    Check for MFA Enabled? --------+
        |                          |
        | No                       |
        |                          | Yes
    Run the wrapped function [END] |
                                   |
        Is user has registered for at least one MFA method? -+
                    |                                        |
                    | No                                     |
                    |                                        |
        Is force registration required? -+                   |
                    |                    |                   | Yes
                    | No                 |                   |
                    |                    | Yes               |
        Run the wrapped function [END]   |                   |
                                         |                   |
                            Open Registration page [END]     |
                                                              |
                                          Open the authentication page [END]

    Args:
        func(Callable[..]): Method to be called if authentcation is passed
    """

    def get_next_url():
        next_url = request.url
        registration_url = url_for('mfa.register')

        if next_url.startswith(registration_url):
            return url_for('browser.index')

        return next_url

    def redirect_to_mfa_validate_url():
        return redirect(login_url("mfa.validate", next_url=get_next_url()))

    def redirect_to_mfa_registration():
        return redirect(login_url("mfa.register", next_url=get_next_url()))

    @wraps(wrapped)
    @login_required
    def inner(*args, **kwargs):
        def execute_func():
            session['mfa_authenticated'] = True
            return wrapped(*args, **kwargs)

        def if_else_func(_func, first, second):
            def if_else_func_inner():
                return _func(first, second)
            return if_else_func_inner

        return mfa_enabled(
            if_else_func(
                mfa_session_authenticated,
                execute_func,
                if_else_func(
                    mfa_user_registered,
                    redirect_to_mfa_validate_url,
                    if_else_func(
                        mfa_user_force_registration_required,
                        redirect_to_mfa_registration,
                        execute_func
                    )
                )
            ),
            execute_func
        )

    return inner


def is_mfa_satisfied() -> bool:
    """
    Checks whether the current session has passed the multi-factor
    authentication requirement, following the same rules as the
    'mfa_required' decorator.

    It is meant for the contexts that cannot redirect the user to the
    validation or the registration page (i.e. Socket.IO event handlers),
    which must refuse the request instead.

    Returns:
        bool: True if MFA is disabled, the session has completed MFA, or the
              user has neither registered an MFA method nor been forced to,
              otherwise False.
    """
    return mfa_enabled(
        lambda: mfa_session_authenticated(
            lambda: True,
            lambda: mfa_user_registered(
                lambda: False,
                lambda: mfa_user_force_registration_required(
                    lambda: False, lambda: True
                )
            )
        ),
        lambda: True
    )


def is_mfa_enabled() -> bool:
    """
    Returns True if MFA is enabled otherwise False

    Returns:
        bool: Is MFA Enabled?
    """
    return mfa_enabled(lambda: True, lambda: False)


def mfa_delete(auth_name: str) -> bool:
    """
    A utility function to delete the auth method for the current user from the
    configuration database.

    Args:
        auth_name (str): Name of the argument

    Returns:
        bool: True if auth method was registered for the current user, and
              delete successfully, otherwise - False
    """
    auth = UserMFA.query.filter_by(
        user_id=current_user.id, mfa_auth=auth_name
    )

    if int(auth.count()) != 0:
        auth.delete()
        db.session.commit()

        return True

    return False


def mfa_add(auth_name: str, options: str) -> None:
    """
    A utility funtion to add/update the auth method in the configuration
    database for the current user with the method specific options.

    e.g. email-address for 'email' method, and 'secret' for the 'authenticator'

    Args:
        auth_name (str): Name of the auth method
        options (str)  : A data options specific to the auth method
    """
    auth = UserMFA.query.filter_by(
        user_id=current_user.id, mfa_auth=auth_name
    ).first()

    if auth is None:
        auth = UserMFA(
            user_id=current_user.id,
            mfa_auth=auth_name,
            options=options
        )
        db.session.add(auth)

    # We will override the existing options
    auth.options = options

    db.session.commit()


def fetch_auth_option(auth_name: str) -> (str, bool):
    """
    A utility function to fetch the extra data, stored as options, for the
    given auth method for the current user.

    Returns a set as (data, Auth method registered?)

    Args:
        auth_name (str): Name of the auth method

    Returns:
        (str, bool): (data, has current user registered for the auth method?)
    """
    auth = UserMFA.query.filter_by(
        user_id=current_user.id, mfa_auth=auth_name
    ).first()

    if auth is None:
        return None, False

    return auth.options, True
