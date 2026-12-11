##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Tests that, in server mode, the SSH tunnel never authenticates with the
ambient credentials (~/.ssh keys, ~/.ssh/config, ssh-agent) of the account
pgAdmin runs as. Plain unit tests: nothing connects to an SSH server or to
Postgres.
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from pgadmin.utils import fs_short_path
from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils.driver.psycopg3 import server_manager as sm

SERVER_MODE_KWARGS = dict(
    host_pkey_directories=[],
    ssh_config_file=os.devnull,
    allow_agent=False,
)


class _PureUnitTestSetupMixin:
    """Skip BaseTestGenerator.setUp's Postgres connection."""

    def setUp(self):
        unittest.TestCase.setUp(self)


def _make_manager(auth, identity_file=None):
    manager = sm.ServerManager.__new__(sm.ServerManager)
    manager.host = 'db.internal'
    manager.port = 5432
    manager.tunnel_host = 'bastion'
    manager.tunnel_port = 22
    manager.tunnel_username = 'alice'
    manager.tunnel_authentication = auth
    manager.tunnel_identity_file = identity_file
    manager.tunnel_keep_alive = 0
    manager.tunnel_object = None
    manager.tunnel_created = False
    return manager


def _run(manager, server_mode, runtime=False, resolved=None,
         password=None):
    """Run create_ssh_tunnel with a mocked SSHTunnel; return
    (result, forwarder mock)."""
    forwarder = MagicMock()
    app = MagicMock()
    app.debug = False
    app.PGADMIN_RUNTIME = runtime
    with patch.object(sm, 'SSHTunnel', forwarder), \
            patch.object(sm, 'User'), \
            patch.object(sm, 'current_user'), \
            patch.object(sm, 'current_app', app), \
            patch.object(sm.config, 'SERVER_MODE', server_mode), \
            patch.object(sm, 'get_complete_file_path',
                         return_value=resolved):
        result = manager.create_ssh_tunnel(password)
    return result, forwarder


class TestSSHTunnelServerModeKwargs(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Server mode disables ~/.ssh keys, ~/.ssh/config and the agent for
    both authentication types."""

    scenarios = [('default', dict())]

    def runTest(self):
        cases = (
            (0, None, None),
            (1, 'key', '/storage/alice/key'),
        )
        for auth, name, resolved in cases:
            result, forwarder = _run(
                _make_manager(auth, name), True, resolved=resolved)
            self.assertEqual(result, (True, None))
            forwarder.assert_called_once()
            kwargs = forwarder.call_args.kwargs
            for key, value in SERVER_MODE_KWARGS.items():
                self.assertEqual(kwargs[key], value, (auth, key))
            self.assertIs(kwargs['allow_agent'], False)


class TestSSHTunnelDesktopModeUnchanged(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """Desktop mode (and the runtime) keeps the forwarder's defaults."""

    scenarios = [
        ('desktop', dict(server_mode=False, runtime=False)),
        ('runtime', dict(server_mode=True, runtime=True)),
    ]

    def runTest(self):
        result, forwarder = _run(
            _make_manager(1, 'key'), self.server_mode, self.runtime,
            resolved='/home/alice/key')
        self.assertEqual(result, (True, None))
        kwargs = forwarder.call_args.kwargs
        self.assertNotIn('host_pkey_directories', kwargs)
        self.assertNotIn('ssh_config_file', kwargs)
        self.assertIs(kwargs['allow_agent'], False)

        result, forwarder = _run(_make_manager(0), self.server_mode,
                                 self.runtime)
        kwargs = forwarder.call_args.kwargs
        self.assertNotIn('host_pkey_directories', kwargs)
        self.assertNotIn('ssh_config_file', kwargs)
        # No password configured: the agent stays enabled, as before.
        self.assertIs(kwargs['allow_agent'], True)


class TestSSHTunnelServerModeMissingIdentityFile(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A missing or unset identity file is an error, never a fallback to
    the service account's keys."""

    scenarios = [
        ('missing', dict(name='nokey')),
        ('unset', dict(name=None)),
    ]

    def runTest(self):
        result, forwarder = _run(
            _make_manager(1, self.name), True, resolved=None)
        forwarder.assert_not_called()
        self.assertFalse(result[0])
        self.assertIn('identity file', result[1])
        self.assertNotIn(os.sep + 'storage', result[1])
        if self.name:
            self.assertIn(self.name, result[1])


class TestSSHTunnelIdentityFileConfinement(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """The identity file is resolved by the real get_complete_file_path():
    a path that climbs out of the user's storage directory, is absolute,
    or goes through a symlink to the service account's key is refused and
    never reaches the forwarder (which would load it as pkey_file)."""

    scenarios = [
        ('inside the storage directory', dict(
            name='mykey', refused=False)),
        ('parent directory', dict(name='../outside_key', refused=True)),
        ('deep traversal', dict(
            name='../../../../../../../../' + 'outside_key', refused=True)),
        ('absolute path of a file outside', dict(
            name='@OUTSIDE@', refused=True)),
        ('symlink inside storage to a file outside', dict(
            name='link', refused=True)),
    ]

    def setUp(self):
        super().setUp()
        self.outer = os.path.realpath(tempfile.mkdtemp(prefix='pga_ssh_'))
        self.addCleanup(shutil.rmtree, self.outer, True)
        self.alice = os.path.join(self.outer, 'storage', 'alice')
        os.makedirs(self.alice)
        self.outside = os.path.join(self.outer, 'outside_key')
        for path in (self.outside, os.path.join(self.alice, 'mykey')):
            with open(path, 'w') as f:
                f.write('not a real key')
        os.symlink(self.outside, os.path.join(self.alice, 'link'))

    def runTest(self):
        name = self.name.replace('@OUTSIDE@', self.outside)
        forwarder = MagicMock()
        app = MagicMock()
        app.debug = False
        app.PGADMIN_RUNTIME = False
        manager = _make_manager(1, name)
        with self.app.test_request_context(), \
                patch.dict(self.app.config, {'SERVER_MODE': True}), \
                patch.object(self.app, 'PGADMIN_RUNTIME', False), \
                patch('pgadmin.utils.get_storage_directory',
                      return_value=self.alice), \
                patch.object(sm, 'SSHTunnel', forwarder), \
                patch.object(sm, 'User'), \
                patch.object(sm, 'current_user'), \
                patch.object(sm, 'current_app', app), \
                patch.object(sm.config, 'SERVER_MODE', True):
            result = manager.create_ssh_tunnel(None)

        if self.refused:
            forwarder.assert_not_called()
            self.assertFalse(result[0])
            # The message names the file as the user typed it, never the
            # resolved storage directory.
            self.assertNotIn(self.alice, result[1])
        else:
            self.assertEqual(result, (True, None))
            # get_complete_file_path() returns the short (8.3) form with
            # forward slashes on Windows, unchanged on POSIX.
            self.assertEqual(
                forwarder.call_args.kwargs['pkey_file'],
                fs_short_path(
                    os.path.join(self.alice, 'mykey')).replace('\\', '/'))


class TestSSHTunnelInvalidNumber(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A tunnel port or keep-alive that is not a number is reported as a
    failure to create the tunnel, not raised."""

    scenarios = [
        ('keep-alive', dict(attr='tunnel_keep_alive')),
        ('port', dict(attr='tunnel_port')),
    ]

    def runTest(self):
        manager = _make_manager(0)
        setattr(manager, self.attr, 'abc')
        result, forwarder = _run(manager, False, password=None)
        forwarder.assert_not_called()
        self.assertFalse(result[0])
        self.assertIn('Failed to create the SSH tunnel', result[1])


class TestSSHTunnelReplacement(
        _PureUnitTestSetupMixin, BaseTestGenerator):
    """A tunnel another connection created whilst this one waited for the
    lock is reused; a dead one is stopped and replaced."""

    scenarios = [
        ('live tunnel is reused', dict(active=True)),
        ('dead tunnel is replaced', dict(active=False)),
    ]

    def runTest(self):
        manager = _make_manager(0)
        existing = MagicMock()
        existing.is_active = self.active
        manager.tunnel_object = existing
        manager.tunnel_created = True
        manager.local_bind_port = 50000

        result, forwarder = _run(manager, False)

        self.assertEqual(result, (True, None))
        if self.active:
            existing.stop.assert_not_called()
            forwarder.assert_not_called()
            self.assertIs(manager.tunnel_object, existing)
            self.assertEqual(manager.local_bind_port, 50000)
        else:
            existing.stop.assert_called_once()
            forwarder.assert_called_once()
            self.assertIs(manager.tunnel_object, forwarder.return_value)
        self.assertFalse(manager.tunnel_lock.locked())
