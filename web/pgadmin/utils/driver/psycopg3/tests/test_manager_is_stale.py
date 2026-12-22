##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Unit tests for Driver._manager_is_stale, Driver._saved_state_is_stale and
Driver._manager_source.

These are pure attribute-comparison tests, run as plain unittest
TestCases without needing a Postgres server connection.
"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy import inspect as sa_inspect

from pgadmin.model import Server, SharedServer
from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils.driver.psycopg3 import Driver


def make_manager(**overrides):
    fields = dict(
        host='old-host', port=5432, db='postgres', user='old-user',
        service=None, tunnel_host=None,
    )
    fields.update(overrides)
    return SimpleNamespace(**fields)


def make_server_data(**overrides):
    fields = dict(
        host='old-host', port=5432, maintenance_db='postgres',
        username='old-user', service=None, tunnel_host=None,
    )
    fields.update(overrides)
    return SimpleNamespace(**fields)


def make_saved_state(**overrides):
    """Mimics the identity fields ServerManager.as_dict() persists into
    the Flask session ('__pgsql_server_managers') alongside the
    serialized password/connections."""
    fields = dict(
        host='old-host', port=5432, db='postgres', user='old-user',
        service=None, tunnel_host=None,
    )
    fields.update(overrides)
    return fields


class _PureUnitTestSetupMixin:
    """setUp here calls unittest.TestCase.setUp directly, skipping
    BaseTestGenerator.setUp's Postgres connection."""

    def setUp(self):
        unittest.TestCase.setUp(self)


class TestManagerIsStaleMatchesUnchanged(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A manager whose identity fields still match the current Server
    row is not stale, even if the row was legitimately edited via the
    normal manager.update() flow elsewhere."""

    scenarios = [('default', dict())]

    def runTest(self):
        manager = make_manager()
        server_data = make_server_data()

        self.assertFalse(Driver._manager_is_stale(manager, server_data))


class TestManagerIsStaleDetectsReusedId(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A manager built from a Server row that no longer matches the
    current row for this id (e.g. the id was reused after the
    configuration database was reset) must be treated as stale."""

    scenarios = [('default', dict())]

    def runTest(self):
        manager = make_manager(host='deleted-server.example.com')
        server_data = make_server_data(host='new-server.example.com')

        self.assertTrue(Driver._manager_is_stale(manager, server_data))


class TestManagerIsStaleChecksEachIdentityField(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Any one of host/port/db/user/service/tunnel_host differing is
    enough to mark the manager stale."""

    scenarios = [('default', dict())]

    def runTest(self):
        server_data = make_server_data()

        for field, value in (
            ('port', 5433),
            ('maintenance_db', 'template1'),
            ('username', 'new-user'),
            ('service', 'myservice'),
            ('tunnel_host', 'bastion.example.com'),
        ):
            manager = make_manager()
            changed_server_data = make_server_data(**{field: value})
            self.assertTrue(
                Driver._manager_is_stale(manager, changed_server_data),
                "expected stale manager when %s changes" % field)


class TestStaleChecksCompareAuthMethod(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """When the owner of a shared server changes its endpoint, each
    non-owner's token method is turned back to password while the
    endpoint fields the other checks compare may stay the same. A cached
    manager or saved state carrying the token method is then stale, so
    it does not go on requesting the user's token. A missing method
    means password, so state saved before it was persisted still
    restores for a password server."""

    scenarios = [('default', dict())]

    def runTest(self):
        revoked = make_server_data(auth_method='password')

        self.assertTrue(Driver._manager_is_stale(
            make_manager(auth_method='entra'), revoked))
        self.assertTrue(Driver._saved_state_is_stale(
            make_saved_state(auth_method='entra'), revoked))

        self.assertFalse(Driver._manager_is_stale(
            make_manager(auth_method='password'), revoked))
        self.assertFalse(Driver._manager_is_stale(
            make_manager(auth_method='password'),
            make_server_data(auth_method=None)))
        self.assertFalse(Driver._saved_state_is_stale(
            make_saved_state(), revoked))
        self.assertTrue(Driver._saved_state_is_stale(
            make_saved_state(), make_server_data(auth_method='entra')))


class TestSavedStateIsStaleMatchesUnchanged(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Serialized session state whose identity fields still match the
    current Server row is safe to restore onto a freshly built
    manager."""

    scenarios = [('default', dict())]

    def runTest(self):
        saved = make_saved_state()
        server_data = make_server_data()

        self.assertFalse(Driver._saved_state_is_stale(saved, server_data))


class TestSavedStateIsStaleDetectsReusedId(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Serialized state left over from a deleted Server row (e.g. after
    the configuration database was reset/restored without restarting
    pgAdmin) must not be restored onto the row that reused its id."""

    scenarios = [('default', dict())]

    def runTest(self):
        saved = make_saved_state(host='deleted-server.example.com')
        server_data = make_server_data(host='new-server.example.com')

        self.assertTrue(Driver._saved_state_is_stale(saved, server_data))


class TestSavedStateIsStaleMissingFieldsAreStale(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """State serialized before identity fields were added to
    ServerManager.as_dict() (i.e. a dict without host/port/etc. keys)
    cannot be verified, so it must be treated as stale rather than
    trusted blindly."""

    scenarios = [('default', dict())]

    def runTest(self):
        saved = {'sid': 1, 'ver': '18.0', 'sversion': 180000,
                 'connections': {}}
        server_data = make_server_data()

        self.assertTrue(Driver._saved_state_is_stale(saved, server_data))


class TestSavedStateIsStaleChecksEachIdentityField(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Any one of host/port/db/user/service/tunnel_host differing is
    enough to discard the serialized state."""

    scenarios = [('default', dict())]

    def runTest(self):
        server_data = make_server_data()

        for field, value in (
            ('port', 5433),
            ('maintenance_db', 'template1'),
            ('username', 'new-user'),
            ('service', 'myservice'),
            ('tunnel_host', 'bastion.example.com'),
        ):
            saved = make_saved_state()
            changed_server_data = make_server_data(**{field: value})
            self.assertTrue(
                Driver._saved_state_is_stale(saved, changed_server_data),
                "expected stale saved state when %s changes" % field)


class TestManagerIsStaleDetectsDifferentPgAdminUser(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A manager built for one pgAdmin user must not be reused for
    another user who logs in on the same browser session, even when
    every connection field matches (issue #6090: the same servers
    re-imported by a new user after the configuration database was
    reset)."""

    scenarios = [('default', dict())]

    def runTest(self):
        manager = make_manager(pga_user='old-user-uniquifier')
        server_data = make_server_data()

        self.assertTrue(Driver._manager_is_stale(
            manager, server_data, 'new-user-uniquifier'))
        self.assertFalse(Driver._manager_is_stale(
            manager, server_data, 'old-user-uniquifier'))


class TestSavedStateIsStaleDetectsDifferentPgAdminUser(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Serialized state saved by one pgAdmin user must not be restored
    for another user on the same browser session, even when every
    connection field matches."""

    scenarios = [('default', dict())]

    def runTest(self):
        saved = make_saved_state(pga_user='old-user-uniquifier')
        server_data = make_server_data()

        self.assertTrue(Driver._saved_state_is_stale(
            saved, server_data, 'new-user-uniquifier'))
        self.assertFalse(Driver._saved_state_is_stale(
            saved, server_data, 'old-user-uniquifier'))


def make_shared_server_row(**overrides):
    """A transient (never added to the session) shared Server row owned
    by user 1."""
    fields = dict(
        id=7, user_id=1, servergroup_id=1, name='shared',
        host='old-host', port=5432, maintenance_db='postgres',
        username='owner-user', service='owner-service',
        tunnel_host='owner-bastion', shared=True,
    )
    fields.update(overrides)
    return Server(**fields)


class TestManagerSourceUsesSharedServerOverlay(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A non-owner's manager for a shared server is built from their
    SharedServer overlay, so its username/service/tunnel host differ
    from the owner's Server row. The manager source must carry the
    overlay, so such a manager compares as not stale rather than having
    its live connection released on every request, and the owner's row
    must be left untouched."""

    scenarios = [('default', dict())]

    def runTest(self):
        server_data = make_shared_server_row()
        shared_server = SharedServer(
            osid=7, user_id=2, servergroup_id=1, name='mine',
            username='other-user', service=None,
            tunnel_host='other-bastion')
        # The manager as the connect endpoint leaves it for the
        # non-owner, after manager.update() with the overlay.
        manager = make_manager(
            user='other-user', service=None, tunnel_host='other-bastion',
            pga_user='other-uniquifier')

        shared_model = MagicMock()
        shared_model.query.filter_by.return_value.first.return_value = \
            shared_server
        module = 'pgadmin.utils.driver.psycopg3'
        with patch(module + '.config.SERVER_MODE', True), \
                patch(module + '.current_user', SimpleNamespace(id=2)), \
                patch(module + '.SharedServer', shared_model):
            source = Driver._manager_source(server_data)

        shared_model.query.filter_by.assert_called_once_with(
            user_id=2, osid=7)
        self.assertIsNot(source, server_data)
        # Never added to a session, so nothing can flush it.
        self.assertTrue(sa_inspect(source).transient)
        self.assertEqual(source.id, 7)
        self.assertEqual(source.username, 'other-user')
        self.assertIsNone(source.service)
        self.assertEqual(source.tunnel_host, 'other-bastion')
        self.assertFalse(Driver._manager_is_stale(
            manager, source, 'other-uniquifier'))
        self.assertFalse(Driver._saved_state_is_stale(
            make_saved_state(user='other-user', service=None,
                             tunnel_host='other-bastion',
                             pga_user='other-uniquifier'),
            source, 'other-uniquifier'))

        # The owner's row itself is unchanged.
        self.assertEqual(server_data.username, 'owner-user')
        self.assertEqual(server_data.service, 'owner-service')
        self.assertEqual(server_data.tunnel_host, 'owner-bastion')
        self.assertTrue(Driver._manager_is_stale(
            manager, server_data, 'other-uniquifier'))


class TestManagerSourceOwnerUsesServerRow(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """The owner of a shared server and anyone in desktop mode get the
    Server row itself. A non-owner with no SharedServer record yet gets
    the overlay of the record they would get: never the owner's token
    method, credentials or client file paths."""

    scenarios = [('default', dict())]

    def runTest(self):
        from pgadmin.browser.server_groups import servers as servers_module
        owner_params = {
            'sslmode': 'verify-full',
            'sslcert': '/home/owner/cert.pem',
            'sslkey': '/home/owner/key.pem',
            'passfile': '/home/owner/.pgpass',
        }
        server_data = make_shared_server_row(
            auth_method='oauth_direct', password=b'owner-secret',
            save_password=1, tunnel_password=b'owner-tunnel',
            tunnel_username='owner-ssh',
            tunnel_identity_file='/home/owner/id_rsa',
            shared_username='shared-user',
            connection_params=dict(owner_params), tags=[{'text': 't'}])
        module = 'pgadmin.utils.driver.psycopg3'

        for server_mode, user_id in ((True, 1), (False, 2), (True, 2)):
            shared_model = MagicMock()
            shared_model.query.filter_by.return_value.first.return_value \
                = None
            user_model = MagicMock()
            user_model.query.filter_by.return_value.first.return_value = \
                SimpleNamespace(username='owner')
            with patch(module + '.config.SERVER_MODE', server_mode), \
                    patch(module + '.current_user',
                          SimpleNamespace(id=user_id)), \
                    patch.object(servers_module, 'current_user',
                                 SimpleNamespace(id=user_id)), \
                    patch.object(servers_module, 'User', user_model), \
                    patch(module + '.SharedServer', shared_model):
                source = Driver._manager_source(server_data)
            if not (server_mode and user_id == 2):
                self.assertIs(source, server_data)
                continue

            self.assertIsNot(source, server_data)
            self.assertTrue(sa_inspect(source).transient)
            self.assertEqual(source.host, server_data.host)
            self.assertEqual(source.auth_method, 'password')
            self.assertEqual(source.username, 'shared-user')
            self.assertIsNone(source.password)
            self.assertFalse(source.save_password)
            self.assertIsNone(source.tunnel_password)
            self.assertIsNone(source.tunnel_username)
            self.assertIsNone(source.tunnel_identity_file)
            self.assertEqual(source.connection_params,
                             {'sslmode': 'verify-full'})
            self.assertIsNot(source.tags, server_data.tags)
            # The owner's row is unchanged.
            self.assertEqual(server_data.auth_method, 'oauth_direct')
            self.assertEqual(server_data.connection_params, owner_params)
            self.assertEqual(server_data.password, b'owner-secret')


class TestManagerSourceWithoutSharedServerHidesOwnerSecrets(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A non-owner with no SharedServer record yet gets the record they
    would be given overlaid, not the owner's row: a manager built from
    the owner's row is not replaced once the record exists if the owner
    shared their own username, and would carry the owner's password,
    credentials and credential file names."""

    scenarios = [('default', dict())]

    def runTest(self):
        from pgadmin.browser.server_groups import servers as servers_module
        server_data = make_shared_server_row(
            shared_username='owner-user', password=b'owner-encrypted',
            tunnel_username='owner-tunnel-user',
            tunnel_identity_file='owner-id', tunnel_authentication=1,
            post_connection_sql='SET role owner',
            connection_params={'sslmode': 'require',
                               'sslkey': 'owner.key',
                               'sslpassword': 'owner-passphrase',
                               'oauth_client_secret': 'owner-secret'})
        shared_model = MagicMock()
        shared_model.query.filter_by.return_value.first.return_value = None
        user_model = MagicMock()
        user_model.query.filter_by.return_value.first.return_value = \
            SimpleNamespace(username='owner')
        module = 'pgadmin.utils.driver.psycopg3'
        user = SimpleNamespace(id=2)
        with patch(module + '.config.SERVER_MODE', True), \
                patch(module + '.current_user', user), \
                patch.object(servers_module, 'current_user', user), \
                patch.object(servers_module, 'User', user_model), \
                patch(module + '.SharedServer', shared_model):
            source = Driver._manager_source(server_data)

        self.assertIsNot(source, server_data)
        self.assertTrue(sa_inspect(source).transient)
        self.assertEqual(source.id, 7)
        self.assertEqual(source.username, 'owner-user')
        self.assertEqual(source.connection_params, {'sslmode': 'require'})
        self.assertIsNone(source.password)
        self.assertIsNone(source.tunnel_username)
        self.assertIsNone(source.tunnel_identity_file)
        self.assertFalse(source.tunnel_authentication)
        self.assertIsNone(source.post_connection_sql)
        # The owner's row itself is unchanged.
        self.assertEqual(server_data.password, b'owner-encrypted')
        self.assertEqual(server_data.connection_params['sslkey'],
                         'owner.key')


class TestManagerSourceDoesNotShareOwnerJsonColumns(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """The overlay must not share the owner row's connection_params (a
    MutableDict) or tags by reference: get_shared_server_properties
    rewrites the sensitive keys in place, and a MutableDict reports that
    change to every row it belongs to, so a shared reference would dirty
    the owner's session-bound row and let a non-owner's commit overwrite
    the owner's SSL and passfile paths."""

    scenarios = [('default', dict())]

    def runTest(self):
        owner_params = {
            'sslcert': '/home/owner/.ssl/cert.pem',
            'sslkey': '/home/owner/.ssl/key.pem',
            'passfile': '/home/owner/.pgpass',
            'sslmode': 'require',
        }
        server_data = make_shared_server_row(
            connection_params=dict(owner_params), tags=['owner-tag'])
        shared_server = SharedServer(
            osid=7, user_id=2, servergroup_id=1, name='mine',
            username='other-user',
            connection_params={'sslcert': '/home/other/cert.pem'})

        shared_model = MagicMock()
        shared_model.query.filter_by.return_value.first.return_value = \
            shared_server
        module = 'pgadmin.utils.driver.psycopg3'
        with patch(module + '.config.SERVER_MODE', True), \
                patch(module + '.current_user', SimpleNamespace(id=2)), \
                patch(module + '.SharedServer', shared_model):
            source = Driver._manager_source(server_data)

        self.assertIsNot(source.connection_params,
                         server_data.connection_params)
        self.assertIsNot(source.tags, server_data.tags)
        self.assertEqual(source.connection_params,
                         {'sslcert': '/home/other/cert.pem',
                          'sslmode': 'require'})
        # The owner's row still holds exactly what it held before.
        self.assertEqual(server_data.connection_params, owner_params)
        self.assertEqual(server_data.tags, ['owner-tag'])


class TestStalePredicatesIgnoreTunnelHostWhenTunnelsUnsupported(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """With SUPPORT_SSH_TUNNEL off, ServerManager.update() stores
    tunnel_host = None whatever the row says, so a row that still
    carries a tunnel host (imported, or saved before the setting was
    turned off) must compare against None rather than being stale on
    every request."""

    scenarios = [('default', dict())]

    def runTest(self):
        module = 'pgadmin.utils.driver.psycopg3'
        server_data = make_server_data(tunnel_host='bastion.example.com')
        manager = make_manager(tunnel_host=None)
        saved = make_saved_state(tunnel_host=None)

        with patch(module + '.config.SUPPORT_SSH_TUNNEL', False):
            self.assertFalse(Driver._manager_is_stale(manager, server_data))
            self.assertFalse(
                Driver._saved_state_is_stale(saved, server_data))

        with patch(module + '.config.SUPPORT_SSH_TUNNEL', True):
            self.assertTrue(Driver._manager_is_stale(manager, server_data))
            self.assertTrue(
                Driver._saved_state_is_stale(saved, server_data))
