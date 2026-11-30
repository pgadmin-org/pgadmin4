##############################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##############################################################################
import datetime
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

import pyotp

from .utils import setup_mfa_app
from pgadmin.authenticate.mfa.authenticator import TOTPAuthenticator
from pgadmin.authenticate.mfa.utils import ValidationException


__MFA_PACKAGE = '.'.join((__package__.split('.'))[:-1])
_SECRET = 'JBSWY3DPEHPK3PXP'


class _FrozenDatetime(datetime.datetime):
    """Stands in for datetime.datetime inside pyotp, with a fixed now()."""
    @classmethod
    def now(cls, tz=None):
        return _NOW


# Mid-way through a 30-second step, so the frozen clock is unambiguous.
_NOW = _FrozenDatetime(2026, 1, 1, 12, 0, 15, tzinfo=datetime.timezone.utc)


def _code(offset):
    """The code for the step *offset* steps away from the frozen clock."""
    return pyotp.TOTP(_SECRET).at(_NOW, offset)


def _with_frozen_clock(fn):
    with patch('pyotp.totp.datetime',
               new=SimpleNamespace(datetime=_FrozenDatetime)):
        return fn()


def check_totp_login_window(test):
    """At login, codes for the current step and one step either side are
    accepted; codes two steps away are rejected."""
    def _fn():
        with patch(__MFA_PACKAGE + '.authenticator.fetch_auth_option',
                   return_value=(_SECRET, True)):
            auth = TOTPAuthenticator()
            for offset in (-1, 0, 1):
                auth.validate(code=_code(offset))
            for offset in (-2, 2):
                with test.assertRaises(ValidationException):
                    auth.validate(code=_code(offset))

    _with_frozen_clock(_fn)


def check_totp_registration_window(test):
    """During registration, codes for the current step and one step either
    side are accepted; codes two steps away are rejected."""
    def _register(code):
        session = {'mfa_authenticator_opt': _SECRET}
        mfa_add = MagicMock()
        with test.app.test_request_context(), \
                patch(__MFA_PACKAGE + '.authenticator.session', new=session), \
                patch(__MFA_PACKAGE + '.authenticator._', new=lambda s: s), \
                patch(__MFA_PACKAGE + '.authenticator.flash'), \
                patch(__MFA_PACKAGE + '.authenticator.mfa_add', new=mfa_add), \
                patch.object(TOTPAuthenticator, '_registration_view',
                             return_value={'view': 'registration'}):
            result = TOTPAuthenticator().registration_view(
                {'VALIDATE': 'validate', 'code': code})
        return result, mfa_add

    def _fn():
        for offset in (-1, 0, 1):
            result, mfa_add = _register(_code(offset))
            test.assertIsNone(result)
            mfa_add.assert_called_once_with('authenticator', _SECRET)
        for offset in (-2, 2):
            result, mfa_add = _register(_code(offset))
            test.assertEqual(result, {'view': 'registration'})
            mfa_add.assert_not_called()

    _with_frozen_clock(_fn)


totp_window_scenarios = [
    (
        "TOTP login accepts one step either side of the current one",
        dict(start=setup_mfa_app, check=check_totp_login_window),
    ),
    (
        "TOTP registration accepts one step either side of the current one",
        dict(start=setup_mfa_app, check=check_totp_registration_window),
    ),
]
