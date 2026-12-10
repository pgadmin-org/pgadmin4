##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for the SSH agent handling in ServerManager.create_ssh_tunnel().

Probing the agent when pgAdmin already has an identity file or a password of
its own produces repeated prompts or denials (#9814), so the agent is disabled
whenever one is configured, even if the identity file turns out to be missing,
since falling back to the agent would authenticate with some other key. It
must stay enabled when no credential is configured at all, because the
forwarder would otherwise have nothing to authenticate with. Its failure to
start is reported as SSHTunnelError, which create_ssh_tunnel() turns into a
friendly message.
"""

from unittest.mock import MagicMock, patch

import config
from pgadmin.utils.route import BaseTestGenerator

import pgadmin.utils.driver.psycopg3.server_manager as server_manager
from pgadmin.utils.ssh_tunnel import SSHTunnelError


class SSHTunnelAllowAgentTestCase(BaseTestGenerator):
    """allow_agent must follow whether a credential is actually present."""

    scenarios = [
        ('Identity file present disables the agent', dict(
            tunnel_authentication=1,
            resolved_identity_file='/tmp/id_rsa',
            stored_password=None,
            expected_allow_agent=False,
        )),
        ('Missing identity file still disables the agent', dict(
            tunnel_authentication=1,
            resolved_identity_file=None,
            stored_password=None,
            expected_allow_agent=False,
        )),
        ('No identity file configured leaves the agent enabled', dict(
            tunnel_authentication=1,
            configured_identity_file=None,
            resolved_identity_file=None,
            stored_password=None,
            expected_allow_agent=True,
        )),
        ('Tunnel password disables the agent', dict(
            tunnel_authentication=0,
            resolved_identity_file=None,
            stored_password='encrypted',
            expected_allow_agent=False,
        )),
        ('No credential at all leaves the agent enabled', dict(
            tunnel_authentication=0,
            resolved_identity_file=None,
            stored_password=None,
            expected_allow_agent=True,
        )),
        ('An empty tunnel password leaves the agent enabled', dict(
            tunnel_authentication=0,
            resolved_identity_file=None,
            stored_password='',
            expected_allow_agent=True,
        )),
        ('A missing credential is reported, not raised', dict(
            tunnel_authentication=0,
            resolved_identity_file=None,
            stored_password=None,
            expected_allow_agent=True,
            forwarder_error=SSHTunnelError(
                'No password or public key available!'),
        )),
    ]

    # Overridden per scenario where the forwarder is meant to fail, or where
    # no identity file is configured.
    forwarder_error = None
    configured_identity_file = 'id_rsa'

    def setUp(self):
        # Deliberately no server connection: this exercises the argument
        # marshalling in create_ssh_tunnel(), not a real tunnel.
        if not config.SUPPORT_SSH_TUNNEL:
            self.skipTest('SSH tunnelling is disabled in this configuration.')

    def _make_manager(self):
        manager = server_manager.ServerManager.__new__(
            server_manager.ServerManager)
        manager.tunnel_authentication = self.tunnel_authentication
        manager.tunnel_host = 'tunnel.example.com'
        manager.tunnel_port = 22
        manager.tunnel_username = 'tunneluser'
        manager.tunnel_identity_file = self.configured_identity_file
        manager.tunnel_keep_alive = 0
        manager.host = 'db.example.com'
        manager.port = 5432
        manager.tunnel_object = None
        manager.tunnel_created = False
        return manager

    def runTest(self):
        manager = self._make_manager()
        forwarder = MagicMock()
        if self.forwarder_error:
            forwarder.return_value.start.side_effect = self.forwarder_error

        # A request context, not just an app context: the failure path calls
        # gettext(), and pgAdmin's locale selector reads the request.
        # Desktop mode: in server mode the agent is always disabled, see
        # test_ssh_tunnel_isolation.py.
        with self.app.test_request_context(), \
            patch.object(config, 'SERVER_MODE', False), \
            patch.object(server_manager, 'SSHTunnel', forwarder), \
            patch.object(server_manager, 'User', MagicMock()), \
            patch.object(server_manager, 'current_user', MagicMock()), \
            patch.object(server_manager, 'get_complete_file_path',
                         return_value=self.resolved_identity_file), \
            patch.object(server_manager, 'get_crypt_key',
                         return_value=(True, 'crypt-key')), \
                patch.object(server_manager, 'decrypt',
                             return_value=b'tunnelpassword'):
            success, error = manager.create_ssh_tunnel(self.stored_password)

        forwarder.assert_called_once()
        kwargs = forwarder.call_args.kwargs
        self.assertEqual(kwargs['allow_agent'], self.expected_allow_agent)

        # The credential itself must reach the forwarder too, not just
        # the flag.
        if self.tunnel_authentication == 1:
            self.assertEqual(kwargs['pkey_file'], self.resolved_identity_file)
        else:
            # A stored password is decrypted; an absent or empty one is
            # passed through untouched.
            expected_password = 'tunnelpassword' \
                if self.stored_password else self.stored_password
            self.assertEqual(kwargs['password'], expected_password)

        if self.forwarder_error:
            self.assertFalse(success)
            self.assertIn('Failed to create the SSH tunnel', error)
        else:
            self.assertTrue(success, msg=error)


class SSHTunnelReplaceDeadTunnelTestCase(BaseTestGenerator):
    """create_ssh_tunnel() stops an earlier tunnel object (for instance one
    check_ssh_tunnel_alive found dead) before it creates a new one, so the
    old one's sockets are released rather than left to the garbage
    collector."""

    def runTest(self):
        manager = server_manager.ServerManager.__new__(
            server_manager.ServerManager)
        manager.tunnel_authentication = 0
        manager.tunnel_host = 'tunnel.example.com'
        manager.tunnel_port = 22
        manager.tunnel_username = 'tunneluser'
        manager.tunnel_keep_alive = 0
        manager.host = 'db.example.com'
        manager.port = 5432
        manager.tunnel_created = False
        old = MagicMock()
        manager.tunnel_object = old
        forwarder = MagicMock()

        with self.app.test_request_context(), \
            patch.object(config, 'SERVER_MODE', False), \
            patch.object(server_manager, 'User', MagicMock()), \
            patch.object(server_manager, 'current_user', MagicMock()), \
            patch.object(server_manager, 'get_crypt_key',
                         return_value=(True, 'crypt-key')), \
                patch.object(server_manager, 'SSHTunnel', forwarder):
            success, error = manager.create_ssh_tunnel('')

        self.assertTrue(success, msg=error)
        old.stop.assert_called_once_with()
        self.assertIs(manager.tunnel_object, forwarder.return_value)
