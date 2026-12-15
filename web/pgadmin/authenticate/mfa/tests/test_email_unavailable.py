##############################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##############################################################################
"""Email MFA is not offered when email is turned off (MAIL_SERVER unset)."""

from unittest.mock import patch, MagicMock

import config
from .utils import setup_mfa_app, MockUserMFA, MockCurrentUserId
from pgadmin.authenticate.mfa import email as email_mfa
from pgadmin.authenticate.mfa import views as mfa_views
from pgadmin.utils.constants import MessageType
from pgadmin.authenticate.mfa.utils import mfa_suppored_methods, \
    user_supported_mfa_methods, user_unavailable_mfa_methods, \
    mfa_user_force_registration_required, mfa_user_registered


__MFA_PACKAGE = '.'.join((__package__.split('.'))[:-1])
_EMAIL = 'jane.doe@example.com'


def _with_user_mfa(test, mail_server, registered, fn):
    """
    Run fn in a request with the given MAIL_SERVER, MFA_SUPPORTED_METHODS
    set to email and the dummy method, and the current user registered for
    the given methods.
    """
    prior = (config.MFA_SUPPORTED_METHODS, config.MFA_FORCE_REGISTRATION)
    # The dummy auth method is registered as 'tests.utils', named 'dummy'.
    config.MFA_SUPPORTED_METHODS = ['email', 'tests.utils']
    config.MFA_FORCE_REGISTRATION = False
    try:
        with test.app.test_request_context(), \
                patch.dict(test.app.config, {'MAIL_SERVER': mail_server}), \
                patch(__MFA_PACKAGE + ".utils.current_user",
                      new=MockCurrentUserId()), \
                patch(__MFA_PACKAGE + ".utils.UserMFA") as mock_user_mfa:
            mock_user_mfa.query.filter_by.return_value.all.return_value = [
                MockUserMFA(1, name, _EMAIL) for name in registered
            ]
            return fn()
    finally:
        config.MFA_SUPPORTED_METHODS, config.MFA_FORCE_REGISTRATION = prior


def check_email_method_follows_mail_setting(test):
    """Email is offered, and counts as a registered method, only when email
    is turned on; a user registered only for email must otherwise set up
    another method rather than skip the second factor."""
    for mail_server, mail_on in (('localhost', True), ('', False),
                                 (None, False)):
        def _fn():
            test.assertEqual('email' in mfa_suppored_methods(), mail_on)
            test.assertIn('dummy', mfa_suppored_methods())
            test.assertEqual(
                'email' in user_supported_mfa_methods(), mail_on
            )
            test.assertEqual(
                [m.name for m in user_unavailable_mfa_methods()],
                [] if mail_on else ['email']
            )
            # MFA_FORCE_REGISTRATION is False, so only an email-only user
            # with email turned off is sent to the registration page.
            test.assertEqual(
                mfa_user_force_registration_required(
                    lambda: True, lambda: False
                ),
                not mail_on
            )

        with test.subTest(mail_server=mail_server):
            _with_user_mfa(test, mail_server, ['email'], _fn)


def check_other_method_still_used_when_mail_off(test):
    """A user registered for email and another method keeps using the other
    method, and is not sent to the registration page."""
    def _fn():
        test.assertEqual(list(user_supported_mfa_methods()), ['dummy'])
        test.assertTrue(mfa_user_registered(lambda: True, lambda: False))

    _with_user_mfa(test, None, ['email', 'dummy'], _fn)


def check_registration_page_explains(test):
    """The registration page tells an email-only user why email can't be
    used, and whether another method can be set up."""
    for other_methods, category in ((True, MessageType.WARNING),
                                    (False, MessageType.ERROR)):
        flash = MagicMock()

        def _fn():
            # The dummy app does not initialise Flask-Babel.
            with patch(__MFA_PACKAGE + ".views.flash", new=flash), \
                    patch(__MFA_PACKAGE + ".views._", new=lambda s: s), \
                    patch(__MFA_PACKAGE + ".email._", new=lambda s: s):
                mfa_views._flash_unavailable_mfa_methods(other_methods)

        with test.subTest(other_methods=other_methods):
            _with_user_mfa(test, None, ['email'], _fn)
            flash.assert_called_once()
            message, msg_category = flash.call_args[0]
            test.assertIn("can't be used at present", message)
            test.assertEqual(msg_category, category)

    # Nothing to say once email is turned on again.
    flash = MagicMock()

    def _fn_mail_on():
        with patch(__MFA_PACKAGE + ".views.flash", new=flash):
            mfa_views._flash_unavailable_mfa_methods(True)

    _with_user_mfa(test, 'localhost', ['email'], _fn_mail_on)
    flash.assert_not_called()


def check_code_not_sent_when_mail_off(test):
    """A request to send a code, e.g. from a page loaded before email was
    turned off, is refused without trying to send email."""
    user = MagicMock(is_authenticated=True)

    with test.app.test_request_context(), \
            patch.dict(test.app.config, {'MAIL_SERVER': None}), \
            patch(__MFA_PACKAGE + ".email.current_user", new=user), \
            patch(__MFA_PACKAGE + ".email._", new=lambda s: s), \
            patch(__MFA_PACKAGE + ".email.send_mail") as send_mail:
        success, http_code, _message = \
            email_mfa._send_code_to_email(_EMAIL)

    test.assertFalse(success)
    test.assertEqual(http_code, 503)
    send_mail.assert_not_called()


email_unavailable_scenarios = [
    (
        "Email MFA is offered only when email is turned on",
        dict(start=setup_mfa_app,
             check=check_email_method_follows_mail_setting),
    ),
    (
        "Another registered MFA method is still used when email is off",
        dict(start=setup_mfa_app,
             check=check_other_method_still_used_when_mail_off),
    ),
    (
        "MFA registration page explains why email can't be used",
        dict(start=setup_mfa_app,
             check=check_registration_page_explains),
    ),
    (
        "Email MFA code is not sent when email is turned off",
        dict(start=setup_mfa_app,
             check=check_code_not_sent_when_mail_off),
    ),
]
