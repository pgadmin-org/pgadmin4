##############################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##############################################################################
"""Socket.IO handlers must refuse a session that has not passed MFA.

Socket.IO handlers do not go through pga_login_required, so they check the
second factor themselves through socket_login_required and
socket_permissions_required, including the namespace 'connect' handlers.
"""
from unittest.mock import patch, MagicMock

from flask_socketio import ConnectionRefusedError

import config
from pgadmin.authenticate import socket_login_required, \
    socket_permissions_required


__MFA_PACKAGE = '.'.join((__package__.split('.'))[:-1])
__AUTH_PACKAGE = '.'.join((__package__.split('.'))[:-2])


def _socket_handlers():
    from pgadmin.tools.erd import connect as erd_connect
    from pgadmin.tools.schema_diff import connect as schema_diff_connect
    from pgadmin.tools.psql import connect as psql_connect

    ran = MagicMock(return_value='ran')
    return ran, [
        ('socket_login_required', socket_login_required(ran)),
        ('socket_permissions_required',
         socket_permissions_required('tools_psql_tool')(ran)),
        ('/erd connect', erd_connect),
        ('/schema_diff connect', schema_diff_connect),
        ('/pty connect', psql_connect),
    ]


def _check_socket_mfa(test, session, registered, force_registration,
                      expect_refused):
    user = MagicMock(is_authenticated=True)
    user.has_permission.return_value = True
    original_force = config.MFA_FORCE_REGISTRATION
    config.MFA_FORCE_REGISTRATION = force_registration
    methods = {'dummy': object()} if registered else {}

    ran, handlers = _socket_handlers()
    try:
        with patch(__AUTH_PACKAGE + '.current_user', user), \
                patch(__AUTH_PACKAGE + '.disconnect'), \
                patch(__MFA_PACKAGE + '.utils.session', session), \
                patch(__MFA_PACKAGE + '.utils.user_supported_mfa_methods',
                      return_value=methods), \
                patch(__MFA_PACKAGE + '.utils.user_unavailable_mfa_methods',
                      return_value=[]):
            for name, handler in handlers:
                if expect_refused:
                    # The guard must refuse with ConnectionRefusedError
                    # before the handler body runs. Catch everything so a
                    # regression -- the guard removed and the body then
                    # running outside a Socket.IO request context -- fails
                    # cleanly here instead of erroring out of the test.
                    try:
                        handler()
                    except ConnectionRefusedError:
                        pass
                    except Exception as exc:
                        test.fail(
                            '{0} did not refuse the session before running; '
                            'it raised {1!r} instead of '
                            'ConnectionRefusedError.'.format(name, exc))
                    else:
                        test.fail('{0} did not refuse an MFA-pending '
                                  'session.'.format(name))
                elif name.startswith('socket_'):
                    # The namespace connect handlers need a live Socket.IO
                    # request to run, so only the bare decorators are run
                    # through to the wrapped function here.
                    test.assertEqual(handler(), 'ran', name)
    finally:
        config.MFA_FORCE_REGISTRATION = original_force

    if expect_refused:
        ran.assert_not_called()


def check_socket_refuses_mfa_pending_session(test):
    _check_socket_mfa(test, {'mfa_authenticated': False}, True, False, True)


def check_socket_refuses_session_without_mfa_flag(test):
    _check_socket_mfa(test, {}, True, False, True)


def check_socket_refuses_forced_unregistered_session(test):
    _check_socket_mfa(test, {}, False, True, True)


def check_socket_allows_mfa_authenticated_session(test):
    _check_socket_mfa(test, {'mfa_authenticated': True}, True, False, False)


def check_socket_allows_unregistered_unforced_session(test):
    _check_socket_mfa(test, {}, False, False, False)


socket_mfa_scenarios = [
    ("Socket handlers refuse an MFA-pending session",
     dict(check=check_socket_refuses_mfa_pending_session)),
    ("Socket handlers refuse a session with no MFA flag",
     dict(check=check_socket_refuses_session_without_mfa_flag)),
    ("Socket handlers refuse an unregistered user when registration is "
     "forced",
     dict(check=check_socket_refuses_forced_unregistered_session)),
    ("Socket handlers allow an MFA-authenticated session",
     dict(check=check_socket_allows_mfa_authenticated_session)),
    ("Socket handlers allow an unregistered user when registration is "
     "optional",
     dict(check=check_socket_allows_unregistered_unforced_session)),
]
