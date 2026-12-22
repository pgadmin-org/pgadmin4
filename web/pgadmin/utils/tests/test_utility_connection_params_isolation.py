##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""utility_connection_params() selects the parameters a utility (pg_dump,
pg_restore, psql, ...) connects with.

The connection manager is authoritative: for a user who does not own a
shared server it is already that user's own view (the per-user view built
for shared servers), so it is returned untouched (their own
sslcert/sslkey/passfile must survive). Only
when there is no manager does the selection fall back to the server row,
which get_server() returns as the OWNER's row for a shared server; there the
owner's credential keys are stripped for anyone who is not the confirmed
owner, so a non-owner never inherits the owner's credentials through the
fallback. These are unit tests over the selection itself, no running
server."""

from types import SimpleNamespace
from unittest.mock import patch

from pgadmin.utils import utility_connection_params
from pgadmin.utils.route import BaseTestGenerator

# Every sensitive key must be stripped on the owner-row fallback for a
# non-owner; the harmless ones survive so the utility connects the same way.
SENSITIVE = {'passfile', 'sslcert', 'sslkey', 'sslpassword', 'sslrootcert',
             'sslcrl', 'sslcrldir', 'sslkeylogfile', 'oauth_client_secret',
             'password'}
HARMLESS = {'sslmode': 'verify-full', 'gssencmode': 'disable'}
# A full owner row: every sensitive key (so a test fails if any one stops
# being stripped) plus the harmless ones.
OWNER_ROW = dict(HARMLESS, **{
    'passfile': '/home/owner/.pgpass',
    'sslcert': '/home/owner/c.crt',
    'sslkey': '/home/owner/c.key',
    'sslpassword': 'owner-ssl-pass',
    'sslrootcert': '/home/owner/root.crt',
    'sslcrl': '/home/owner/root.crl',
    'sslcrldir': '/home/owner/crldir',
    'sslkeylogfile': '/home/owner/keylog',
    'oauth_client_secret': 'owner-oauth',
    'password': 'owner-param-pass',
})


# A server row that holds only sensitive keys (the owner configured no
# harmless parameter): a non-owner fallback strips it to nothing.
CREDS_ONLY = {key: OWNER_ROW[key] for key in SENSITIVE}


def _server(user_id, shared, params):
    return SimpleNamespace(id=7, user_id=user_id, shared=shared,
                           connection_params=dict(params))


class UtilityConnectionParamsIsolationTestCase(BaseTestGenerator):
    """The manager is returned untouched; the owner-row fallback strips the
    owner's credentials for anyone who is not the confirmed owner."""

    scenarios = [
        # --- The manager is authoritative: returned as-is, never stripped. ---
        # The regression this guards against: a non-owner's OWN credentials
        # live in their manager view, and must survive.
        ('non-owner manager keeps the user own sslcert',
         dict(current_user_id=2, server_user_id=1, shared=True,
              manager_params={'sslmode': 'require',
                              'sslcert': '/home/bob/c.crt'},
              expect={'sslmode': 'require', 'sslcert': '/home/bob/c.crt'})),
        # An empty manager view is treated like no manager: the selection
        # falls back to the owner's row, where the credentials are stripped
        # for the non-owner. Only the harmless parameters survive, never the
        # owner's secrets.
        ('empty manager view falls back and strips for a non-owner',
         dict(current_user_id=2, server_user_id=1, shared=True,
              manager_params={}, expect=dict(HARMLESS))),
        # A non-owner's manager view with their own credentials AND harmless
        # parameters is returned whole: the manager is never stripped.
        ('non-owner manager with own creds and harmless is returned whole',
         dict(current_user_id=2, server_user_id=1, shared=True,
              manager_params={'sslmode': 'verify-full',
                              'sslcert': '/home/bob/c.crt',
                              'sslkey': '/home/bob/c.key',
                              'passfile': '/home/bob/.pgpass'},
              expect={'sslmode': 'verify-full',
                      'sslcert': '/home/bob/c.crt',
                      'sslkey': '/home/bob/c.key',
                      'passfile': '/home/bob/.pgpass'})),
        # The owner's manager view is returned whole.
        ('owner manager is returned untouched',
         dict(current_user_id=1, server_user_id=1, shared=True,
              manager_params=dict(OWNER_ROW), expect=dict(OWNER_ROW))),

        # --- No manager: fall back to the server (owner's) row. ---
        # A non-owner loses every sensitive key, keeps the harmless ones.
        ('no manager, non-owner: all credentials stripped',
         dict(current_user_id=2, server_user_id=1, shared=True,
              manager_params='none', expect=dict(HARMLESS))),
        # The owner keeps every parameter on the fallback row.
        ('no manager, owner: keeps everything',
         dict(current_user_id=1, server_user_id=1, shared=True,
              manager_params='none', expect=dict(OWNER_ROW))),
        # Fail closed: when the current user cannot be identified, the
        # fallback row is the owner's, so the credentials are stripped.
        ('no manager, unknown user: fails closed and strips',
         dict(current_user_id=None, server_user_id=1, shared=True,
              manager_params='none', expect=dict(HARMLESS))),
        # The shared check guards the strip: a non-shared server is the user's
        # own, so nothing is stripped even when the ids differ.
        ('no manager, non-shared server: untouched',
         dict(current_user_id=2, server_user_id=1, shared=False,
              manager_params='none', expect=dict(OWNER_ROW))),
        # The shared check also scopes the fail-closed strip: an unidentified
        # user on a NON-shared server is not stripped.
        ('no manager, unknown user, non-shared: untouched',
         dict(current_user_id=None, server_user_id=1, shared=False,
              manager_params='none', expect=dict(OWNER_ROW))),
        # A non-owner falling back to a row of only credentials gets nothing.
        ('no manager, non-owner, credentials-only row: yields nothing',
         dict(current_user_id=2, server_user_id=1, shared=True,
              manager_params='none', server_params=dict(CREDS_ONLY),
              expect={})),
        # A non-owner falling back to a row of only harmless parameters keeps
        # them all: there is nothing sensitive to strip.
        ('no manager, non-owner, harmless-only row: kept',
         dict(current_user_id=2, server_user_id=1, shared=True,
              manager_params='none', server_params=dict(HARMLESS),
              expect=dict(HARMLESS))),
        # No manager and no server: nothing to select.
        ('no manager and no server: yields nothing',
         dict(current_user_id=2, server_user_id=1, shared=True,
              manager_params='none', server_none=True, expect=None)),
    ]

    def runTest(self):
        # The server row's parameters default to a full owner row, but a
        # scenario may give its own (credentials-only, harmless-only, ...).
        server_params = getattr(self, 'server_params', None) or dict(OWNER_ROW)
        if getattr(self, 'server_none', False):
            server = None
        else:
            server = _server(self.server_user_id, self.shared, server_params)

        # 'none' means no manager at all (fallback path); a dict means a
        # manager carrying that view.
        if self.manager_params == 'none':
            manager = None
        else:
            manager = SimpleNamespace(connection_params=self.manager_params)

        user = SimpleNamespace() if self.current_user_id is None \
            else SimpleNamespace(id=self.current_user_id)
        # utility_connection_params reads current_user from flask_security.
        with patch('flask_security.current_user', user):
            result = utility_connection_params(manager, server)

        self.assertEqual(result, self.expect)

        # A non-owner must never carry a sensitive key out of the fallback; the
        # only keys that may survive are harmless ones.
        if server is not None and self.shared and self.current_user_id != \
                self.server_user_id and manager is None:
            for key in SENSITIVE:
                self.assertNotIn(
                    key, result or {},
                    'Sensitive key "{0}" must not reach the utility'.format(
                        key))

        # The server row object is never mutated by the selection.
        if server is not None:
            self.assertEqual(server.connection_params, server_params)
