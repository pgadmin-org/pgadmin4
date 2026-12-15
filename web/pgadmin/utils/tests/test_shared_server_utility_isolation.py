##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A utility (pg_dump, pg_restore, psql, maintenance, ...) started against
a shared server by a user who does not own it must connect with that user's
own credentials, never the owner's.

These are server-mode integration tests over the REAL path a utility takes:
get_server() (which returns the owner's row for a shared server), a real
connection manager built for the current user, utility_connection_params()
and connection_params_to_env(). No mocks.

The connection manager built for a non-owner is already their own filtered
view (the per-user view built for shared servers): the owner's credentials
removed, their own in place. utility_connection_params() returns that view
untouched, so a non-owner's own credentials survive while the owner's never
reach them. When the owner configured only credential parameters, the
non-owner's overlay is empty, so the manager yields nothing and the selection
falls back to the owner's row, where the credentials are stripped: the result
must be empty, not the owner's. These tests exercise that real path and
assert no owner credential reaches the utility's environment or --dbname
string.
"""

import uuid

import config
from pgadmin.utils.route import BaseTestGenerator

# Harmless parameters survive the non-owner overlay; credential ones never
# reach a non-owner.
HARMLESS = {'sslmode': 'verify-full', 'gssencmode': 'disable'}
CREDS = {
    'sslcert': '/home/owner/uc-own.crt',
    'sslkey': '/home/owner/uc-own.key',
    'passfile': '/home/owner/uc-own.pgpass',
    'sslpassword': 'uc-owner-ssl-secret',
    'oauth_client_secret': 'uc-owner-oauth-secret',
    'password': 'uc-owner-param-secret',
}
CRED_KEYS = set(CREDS)
# The values and file paths that must never show up in the utility's
# environment for a non-owner.
CRED_STRINGS = set(CREDS.values())


class SharedServerUtilityIsolationTestCase(BaseTestGenerator):
    """utility_connection_params() and the environment it produces never
    hand a non-owner the owner's credentials, while the owner keeps them."""

    scenarios = [
        # The owner mixed harmless and credential parameters: the non-owner
        # overlay keeps the harmless ones, so the selection comes from the
        # manager and the credentials are absent.
        ('non-owner, mixed params: credentials dropped, harmless kept',
         dict(role='bob', params=dict(HARMLESS, **CREDS),
              expect_harmless=True, expect_empty=False, owner_full=False)),
        # The owner configured ONLY credential parameters: the non-owner
        # overlay is empty, so the manager yields nothing and the selection
        # falls back to the owner's row, where the credentials are stripped.
        # The result must be empty, not the owner's.
        ('non-owner, all-credential params: manager yields nothing',
         dict(role='bob', params=dict(CREDS),
              expect_harmless=False, expect_empty=True, owner_full=False)),
        # The owner of the server keeps all of their own parameters.
        ('owner, mixed params: keeps everything',
         dict(role='owner', params=dict(HARMLESS, **CREDS),
              expect_harmless=True, expect_empty=False, owner_full=True)),
        ('owner, all-credential params: keeps everything',
         dict(role='owner', params=dict(CREDS),
              expect_harmless=False, expect_empty=False, owner_full=True)),
    ]

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest('Shared servers only exist in server mode.')
        # No Postgres connection is needed: skip BaseTestGenerator's setup.
        import unittest
        unittest.TestCase.setUp(self)
        self._created = []
        with self.app.app_context():
            from pgadmin.model import db, ServerGroup, Server
            suffix = uuid.uuid4().hex[:8]
            self.owner_id = self._user('uc-owner-%s@example.com' % suffix)
            self.bob_id = self._user('uc-bob-%s@example.com' % suffix)
            sg = ServerGroup(user_id=self.owner_id, name='uc-grp-%s' % suffix)
            db.session.add(sg)
            db.session.commit()
            self._created.append((ServerGroup, sg.id))
            srv = Server(
                user_id=self.owner_id, servergroup_id=sg.id,
                name='uc-shared-%s' % suffix, host='localhost', port=5432,
                maintenance_db='postgres', username='postgres', shared=True,
                shared_username='postgres',
                connection_params=dict(self.params))
            db.session.add(srv)
            db.session.commit()
            self.sid = srv.id

    def _user(self, email):
        from pgadmin.model import db, User
        u = User.query.filter_by(username=email).first()
        if u is None:
            u = User(username=email, email=email, password='x', active=True,
                     fs_uniquifier=uuid.uuid4().hex, auth_source='internal')
            db.session.add(u)
            db.session.commit()
        self._created.append((User, u.id))
        return u.id

    def runTest(self):
        from flask_security import login_user, logout_user
        from config import PG_DEFAULT_DRIVER
        from pgadmin.model import User
        from pgadmin.utils import (utility_connection_params,
                                   connection_params_to_env)
        from pgadmin.utils.driver import get_driver
        from pgadmin.utils.server_access import get_server

        uid = self.owner_id if self.role == 'owner' else self.bob_id
        with self.app.test_request_context():
            user = User.query.get(uid)
            login_user(user)
            server = get_server(self.sid)
            manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(
                self.sid)
            params = utility_connection_params(manager, server) or {}
            env = connection_params_to_env(params)
            logout_user()

        # get_server returns the owner's row for a shared server.
        self.assertIsNotNone(server)
        self.assertEqual(server.user_id, self.owner_id)

        env_blob = ' '.join('%s=%s' % (k, v) for k, v in env.items())

        if self.owner_full:
            # The owner keeps every parameter they stored.
            self.assertEqual(params, self.params)
        else:
            # A non-owner never receives any credential key ...
            leaked_keys = [k for k in CRED_KEYS if k in params]
            self.assertEqual(leaked_keys, [],
                             'credential keys leaked: %s' % leaked_keys)
            # ... nor any credential value or file path in the environment.
            leaked_env = [s for s in CRED_STRINGS if s in env_blob]
            self.assertEqual(leaked_env, [],
                             'credentials leaked to env: %s' % leaked_env)
            if self.expect_empty:
                self.assertEqual(params, {})
            if self.expect_harmless:
                for key, value in HARMLESS.items():
                    self.assertEqual(params.get(key), value)

        # The stored row is never mutated by the selection.
        with self.app.app_context():
            from pgadmin.model import Server
            self.assertEqual(
                Server.query.get(self.sid).connection_params, self.params)

    def tearDown(self):
        if not config.SERVER_MODE:
            return
        with self.app.app_context():
            from pgadmin.model import db, Server, SharedServer
            SharedServer.query.filter_by(osid=self.sid).delete()
            Server.query.filter_by(id=self.sid).delete()
            for model, pk in reversed(self._created):
                row = model.query.get(pk)
                if row is not None:
                    db.session.delete(row)
            db.session.commit()
