##############################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##############################################################################
"""Verify that the number of MFA codes a user may try is limited, so that
the codes cannot be guessed."""

import threading
import time
from unittest.mock import patch

import pyotp

import config
from .utils import setup_mfa_app
from pgadmin.authenticate.mfa import utils as mfa_utils
from pgadmin.authenticate.mfa import views as mfa_views
from pgadmin.authenticate.mfa.authenticator import TOTPAuthenticator
from pgadmin.authenticate.mfa.utils import ValidationException, \
    TooManyAttemptsException


__MFA_PACKAGE = '.'.join((__package__.split('.'))[:-1])
_SECRET = pyotp.random_base32()
_WRONG = '000000'


class _User:
    id = 1
    username = 'jane.doe@example.com'


class _Clock:
    """A clock for the attempt limit that only moves when told to."""
    def __init__(self):
        self.now = time.time()

    def time(self):
        return self.now


def _wrong_code():
    """A six-digit code that is not currently valid for _SECRET."""
    totp = pyotp.TOTP(_SECRET)
    return next(c for c in ('000000', '111111', '222222')
                if not totp.verify(c))


def _validate(code, mfa_auth=None):
    """Validate the code as /mfa/validate does, with the TOTP method."""
    mfa_auth = mfa_auth or TOTPAuthenticator()
    handler = getattr(mfa_views, '__handle_mfa_validation_request')
    handler('authenticator', {'authenticator': mfa_auth}, {'code': code})


def _run(test, fn, max_attempts=5, lockout_period=300):
    mfa_utils._mfa_attempts.clear()
    clock = _Clock()
    try:
        with test.app.test_request_context(), \
                patch.object(config, 'MFA_MAX_ATTEMPTS', max_attempts), \
                patch.object(config, 'MFA_LOCKOUT_PERIOD', lockout_period), \
                patch.object(mfa_utils, 'time', clock), \
                patch(__MFA_PACKAGE + '.views.current_user', new=_User()), \
                patch(__MFA_PACKAGE + '.authenticator.fetch_auth_option',
                      return_value=(_SECRET, True)):
            fn(clock)
    finally:
        mfa_utils._mfa_attempts.clear()


def _fail_until_locked(test, attempts):
    for _ in range(attempts - 1):
        with test.assertRaises(ValidationException) as cm:
            _validate(_wrong_code())
        test.assertNotIsInstance(cm.exception, TooManyAttemptsException)
    with test.assertRaises(TooManyAttemptsException):
        _validate(_wrong_code())


def check_totp_locked_after_max_attempts(test):
    """After MFA_MAX_ATTEMPTS wrong TOTP codes, even the correct code is
    refused until MFA_LOCKOUT_PERIOD has passed."""
    def _fn(clock):
        _fail_until_locked(test, config.MFA_MAX_ATTEMPTS)

        with test.assertRaises(TooManyAttemptsException):
            _validate(pyotp.TOTP(_SECRET).now())

        clock.now += config.MFA_LOCKOUT_PERIOD - 1
        with test.assertRaises(TooManyAttemptsException):
            _validate(pyotp.TOTP(_SECRET).now())

        clock.now += 1
        _validate(pyotp.TOTP(_SECRET).now())
        test.assertNotIn(_User.id, mfa_utils._mfa_attempts)

    _run(test, _fn)


def check_correct_code_resets_count(test):
    """A correct code clears the count of failed attempts."""
    def _fn(clock):
        for _ in range(2):
            for _ in range(config.MFA_MAX_ATTEMPTS - 1):
                with test.assertRaises(ValidationException):
                    _validate(_wrong_code())
            _validate(pyotp.TOTP(_SECRET).now())

    _run(test, _fn)


def check_max_attempts_non_default(test):
    """A non-default MFA_MAX_ATTEMPTS is read at runtime."""
    _run(test, lambda clock: _fail_until_locked(test, 2), max_attempts=2)


def check_max_attempts_below_one(test):
    """Values below 1 are treated as 1, so attempts are never unlimited."""
    _run(test, lambda clock: _fail_until_locked(test, 1), max_attempts=0)


def check_any_method_is_counted(test):
    """The limit applies whichever MFA method is used."""
    class _Method:
        def validate(self, **kwargs):
            raise ValidationException('Invalid code')

    def _fn(clock):
        for _ in range(config.MFA_MAX_ATTEMPTS - 1):
            with test.assertRaises(ValidationException):
                _validate(_WRONG, _Method())
        with test.assertRaises(TooManyAttemptsException):
            _validate(_WRONG, _Method())
        # The count is per user, not per method.
        with test.assertRaises(TooManyAttemptsException):
            _validate(pyotp.TOTP(_SECRET).now())

    _run(test, _fn)


def check_attempts_are_atomic(test):
    """Concurrent requests cannot check more codes than allowed."""
    num_threads = 20
    barrier = threading.Barrier(num_threads)
    checked = []

    class _Method:
        def validate(self, **kwargs):
            checked.append(1)
            raise ValidationException('Invalid code')

    def _fn(clock):
        def _guess(ctx):
            with ctx:
                barrier.wait()
                try:
                    _validate(_WRONG, _Method())
                except ValidationException:
                    pass

        threads = [
            threading.Thread(target=_guess,
                             args=(test.app.test_request_context(),))
            for _ in range(num_threads)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        test.assertEqual(len(checked), config.MFA_MAX_ATTEMPTS)

    _run(test, _fn)


def check_lock_refuses_every_further_attempt(test):
    """Once the limit is reached every further attempt is refused, for that
    user only. Without this check the count could grow but nothing would
    ever be refused."""
    def _fn(clock):
        for _ in range(config.MFA_MAX_ATTEMPTS):
            mfa_utils.mfa_start_attempt(_User.id)
        test.assertTrue(mfa_utils.mfa_attempts_exhausted(_User.id))

        for _ in range(3):
            with test.assertRaises(TooManyAttemptsException):
                mfa_utils.mfa_start_attempt(_User.id)

        # Another user is not locked by it.
        mfa_utils.mfa_start_attempt(_User.id + 1)
        test.assertFalse(mfa_utils.mfa_attempts_exhausted(_User.id + 1))

    _run(test, _fn)


def check_lock_survives_a_new_login(test):
    """The lock is kept per user, so logging in again, which gives a new
    session, does not clear it: even the correct code is refused."""
    def _fn(clock):
        _fail_until_locked(test, config.MFA_MAX_ATTEMPTS)

        with test.app.test_request_context():
            with test.assertRaises(TooManyAttemptsException):
                _validate(pyotp.TOTP(_SECRET).now())
            test.assertTrue(mfa_utils.mfa_attempts_exhausted(_User.id))

    _run(test, _fn)


def check_old_failures_are_forgotten(test):
    """A few wrong codes made long ago must not count against a user who
    makes one now: after a whole MFA_LOCKOUT_PERIOD with no attempt, the
    count starts again."""
    def _fn(clock):
        for _ in range(config.MFA_MAX_ATTEMPTS - 1):
            with test.assertRaises(ValidationException) as cm:
                _validate(_wrong_code())
            test.assertNotIsInstance(cm.exception, TooManyAttemptsException)

        clock.now += config.MFA_LOCKOUT_PERIOD + 1

        # The earlier failures are gone, so a full set is needed again.
        _fail_until_locked(test, config.MFA_MAX_ATTEMPTS)

    _run(test, _fn, max_attempts=3)


def check_recent_failures_still_count(test):
    """Failures that are not yet a whole MFA_LOCKOUT_PERIOD old still
    count, and so does a slow trickle of them, so that the limit cannot be
    got round by guessing a little at a time."""
    def _fn(clock):
        for _ in range(config.MFA_MAX_ATTEMPTS - 1):
            with test.assertRaises(ValidationException) as cm:
                _validate(_wrong_code())
            test.assertNotIsInstance(cm.exception, TooManyAttemptsException)
            clock.now += config.MFA_LOCKOUT_PERIOD - 1

        with test.assertRaises(TooManyAttemptsException):
            _validate(_wrong_code())

    _run(test, _fn, max_attempts=3)


def check_lockout_period_below_one(test):
    """A MFA_LOCKOUT_PERIOD below 1 is treated as 1 second, so it is never
    zero. It is a very short wait, which the documentation says is almost
    no limit at all."""
    def _fn(clock):
        _fail_until_locked(test, config.MFA_MAX_ATTEMPTS)

        with test.assertRaises(TooManyAttemptsException):
            _validate(pyotp.TOTP(_SECRET).now())

        clock.now += 1
        _validate(pyotp.TOTP(_SECRET).now())

    _run(test, _fn, max_attempts=3, lockout_period=0)


def check_view_logs_out_when_locked(test):
    """/mfa/validate logs the user out once the attempts are exhausted."""
    def _handler(*args):
        raise TooManyAttemptsException('Too many failed attempts.')

    with patch(__MFA_PACKAGE + '.views.current_user', new=_User()), \
            patch(__MFA_PACKAGE + '.views.user_supported_mfa_methods',
                  return_value={}), \
            patch.object(mfa_views, '__handle_mfa_validation_request',
                         new=_handler), \
            patch(__MFA_PACKAGE + '.views._', new=lambda s: s), \
            patch(__MFA_PACKAGE + '.views.logout_user') as logout, \
            patch(__MFA_PACKAGE + '.views.get_safe_post_logout_redirect',
                  return_value='/login'):
        response = test.tester.post(
            '/mfa/validate',
            data={'mfa_method': 'authenticator', 'code': _WRONG},
            follow_redirects=False,
        )

    test.assertEqual(response.status_code, 302)
    test.assertTrue(response.headers['Location'].endswith('/login'))
    logout.assert_called_once()


def _setup_mfa_app_with_routes(test):
    prior_server_mode = getattr(config, 'SERVER_MODE', False)
    config.SERVER_MODE = True
    try:
        setup_mfa_app(test)
        # The dummy app has no CSRF setup. /mfa/validate checks the token on
        # POST with pgCSRFProtect.protect(), which reads this setting; an
        # empty list turns the check off here. CSRF itself is covered
        # against the real app by test_mfa_routes_guard.
        test.app.config['WTF_CSRF_METHODS'] = []
    finally:
        config.SERVER_MODE = prior_server_mode


attempt_limit_scenarios = [
    (
        "TOTP codes are refused for a while after too many wrong codes",
        dict(start=setup_mfa_app,
             check=check_totp_locked_after_max_attempts),
    ),
    (
        "A correct MFA code resets the count of failed attempts",
        dict(start=setup_mfa_app, check=check_correct_code_resets_count),
    ),
    (
        "MFA attempt limit honours a non-default MFA_MAX_ATTEMPTS",
        dict(start=setup_mfa_app, check=check_max_attempts_non_default),
    ),
    (
        "MFA attempt limit below 1 is treated as 1",
        dict(start=setup_mfa_app, check=check_max_attempts_below_one),
    ),
    (
        "MFA attempt limit applies to every method",
        dict(start=setup_mfa_app, check=check_any_method_is_counted),
    ),
    (
        "MFA attempt limit holds for concurrent requests",
        dict(start=setup_mfa_app, check=check_attempts_are_atomic),
    ),
    (
        "/mfa/validate logs the user out after too many attempts",
        dict(start=_setup_mfa_app_with_routes,
             check=check_view_logs_out_when_locked),
    ),
    (
        "MFA attempt limit refuses every attempt once reached, per user",
        dict(start=setup_mfa_app,
             check=check_lock_refuses_every_further_attempt),
    ),
    (
        "MFA attempt limit is not cleared by logging in again",
        dict(start=setup_mfa_app, check=check_lock_survives_a_new_login),
    ),
    (
        "MFA failed attempts older than the lockout period are forgotten",
        dict(start=setup_mfa_app, check=check_old_failures_are_forgotten),
    ),
    (
        "MFA recent failed attempts, and a slow trickle of them, still count",
        dict(start=setup_mfa_app, check=check_recent_failures_still_count),
    ),
    (
        "MFA lockout period below 1 is treated as 1 second",
        dict(start=setup_mfa_app, check=check_lockout_period_below_one),
    ),
]
