##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL License
#
##########################################################################

"""A user who does not own a shared server sets their own SSH tunnel, and
the SSH server decides where a tunnelled connection ends up, so the
owner's password exec command must not run for them unless their tunnel
is the owner's."""

import unittest
import uuid
from unittest.mock import MagicMock, patch

from pgadmin.model import db, Server, ServerGroup, SharedServer, User
from pgadmin.utils.constants import INTERNAL
from pgadmin.utils.driver.psycopg3 import Driver
from pgadmin.utils.passexec import ServerPasswordExec, build_passexec, \
    effective_tunnel, passexec_details_changed, _tunnel_key
from pgadmin.utils.route import BaseTestGenerator

CMDS = {'vault': ['/bin/get-pass'], 'other': ['/bin/other']}
BASTION = dict(use_ssh_tunnel=1, tunnel_host='bastion.example.com',
               tunnel_port=22)
NO_TUNNEL = dict(use_ssh_tunnel=0, tunnel_host=None, tunnel_port=22)


def _tunnel(base, **kw):
    t = dict(base)
    t.update(kw)
    return t


class TestPassexecSharedServerTunnel(BaseTestGenerator):
    """An administrator shares a server that has a password exec command;
    another user connects to it with the tunnel given in the scenario,
    either inheriting the owner's command or choosing one of their own."""

    scenarios = [
        ('Inherited command, same tunnel',
         dict(owner=BASTION, user=BASTION, own=None, runs=True)),
        ('Explicit command, same tunnel',
         dict(owner=BASTION, user=BASTION, own='other', runs=True)),
        ('Inherited command, no tunnel on either side',
         dict(owner=NO_TUNNEL, user=NO_TUNNEL, own=None, runs=True)),
        ('Explicit command, no tunnel on either side',
         dict(owner=NO_TUNNEL, user=NO_TUNNEL, own='other', runs=True)),
        ('Inherited command, different tunnel host',
         dict(owner=BASTION,
              user=_tunnel(BASTION, tunnel_host='evil.example.net'),
              own=None, runs=False)),
        ('Explicit command, different tunnel host',
         dict(owner=BASTION,
              user=_tunnel(BASTION, tunnel_host='evil.example.net'),
              own='other', runs=False)),
        ('Inherited command, different tunnel port',
         dict(owner=BASTION, user=_tunnel(BASTION, tunnel_port=2222),
              own=None, runs=False)),
        ('Explicit command, different tunnel port',
         dict(owner=BASTION, user=_tunnel(BASTION, tunnel_port=2222),
              own='other', runs=False)),
        ('Inherited command, owner has a tunnel the user lacks',
         dict(owner=BASTION, user=NO_TUNNEL, own=None, runs=False)),
        ('Explicit command, owner has a tunnel the user lacks',
         dict(owner=BASTION, user=NO_TUNNEL, own='other', runs=False)),
        ('Inherited command, user adds a tunnel the owner lacks',
         dict(owner=NO_TUNNEL, user=BASTION, own=None, runs=False)),
        ('An unset port is port 22',
         dict(owner=_tunnel(BASTION, tunnel_port=None), user=BASTION,
              own=None, runs=True)),
        ('Tunnel host names are compared without regard to case',
         dict(owner=BASTION,
              user=_tunnel(BASTION, tunnel_host='Bastion.Example.COM'),
              own=None, runs=True)),
        ('A different tunnel username is the same tunnel',
         dict(owner=_tunnel(BASTION, tunnel_username='admin'),
              user=_tunnel(BASTION, tunnel_username='jane'),
              own=None, runs=True)),
        ('Tunnel settings ignored when SSH tunnels are not supported',
         dict(owner=NO_TUNNEL,
              user=_tunnel(BASTION, tunnel_host='evil.example.net'),
              own=None, runs=True, support_ssh_tunnel=False)),
        ("The owner's own connection through their tunnel",
         dict(owner=BASTION, user=None, own=None, runs=True)),
    ]

    def setUp(self):
        self.created = []
        tag = uuid.uuid4().hex[:8]
        self.support = getattr(self, 'support_ssh_tunnel', True)
        with self.app.app_context():
            admin = self._add(User(
                username='pt-admin-{0}@example.com'.format(tag),
                email=None, active=True, auth_source=INTERNAL,
                fs_uniquifier=uuid.uuid4().hex))
            user = self._add(User(
                username='pt-user-{0}@example.com'.format(tag),
                email=None, active=True, auth_source=INTERNAL,
                fs_uniquifier=uuid.uuid4().hex))
            admin_group = self._add(
                ServerGroup(user_id=admin.id, name='Production'))
            user_group = self._add(
                ServerGroup(user_id=user.id, name='Mine'))
            shared = self._add(Server(
                user_id=admin.id, servergroup_id=admin_group.id,
                name='shared', host='db.example.com', port=5432,
                maintenance_db='postgres', username='app',
                save_password=0, shared=True, passexec_name='vault',
                **self.owner))
            user_tunnel = self.user if self.user is not None else NO_TUNNEL
            self._add(SharedServer(
                osid=shared.id, user_id=user.id,
                server_owner=admin.username,
                servergroup_id=user_group.id, name='shared',
                host='db.example.com', port=5432,
                maintenance_db='postgres', username='app',
                save_password=0, shared=True, passexec_name=self.own,
                **user_tunnel))
            self.shared_id = shared.id
            # self.user is None for the owner's own connection.
            connecting = admin if self.user is None else user
            self.connecting = MagicMock(
                id=connecting.id, username=connecting.username,
                auth_source=INTERNAL,
                fs_uniquifier=connecting.fs_uniquifier,
                is_authenticated=True)

    def _add(self, obj):
        db.session.add(obj)
        db.session.commit()
        self.created.append(obj)
        return obj

    def _patches(self):
        return (patch('pgadmin.utils.passexec.config.SERVER_MODE', True),
                patch('pgadmin.utils.passexec.config.SUPPORT_SSH_TUNNEL',
                      self.support),
                patch('pgadmin.utils.passexec.config.'
                      'SERVER_PASSEXEC_COMMANDS', CMDS, create=True),
                patch('pgadmin.utils.passexec.current_user',
                      self.connecting),
                patch('pgadmin.utils.driver.psycopg3.current_user',
                      self.connecting))

    def _source(self):
        # What the connection manager is built from: for a user who does
        # not own the server, their overlay.
        return Driver._manager_source(Server.query.get(self.shared_id))

    def _build(self):
        p = self._patches()
        with self.app.test_request_context('/'), \
                p[0], p[1], p[2], p[3], p[4], \
                patch.object(self.app.logger, 'warning') as warning:
            return build_passexec(self._source()), warning

    def _changed(self, pexec):
        p = self._patches()
        with self.app.test_request_context('/'), \
                p[0], p[1], p[2], p[3], p[4]:
            return passexec_details_changed(pexec, self._source())

    def runTest(self):
        pexec, warning = self._build()
        if not self.runs:
            self.assertIsNone(pexec)
            self.assertTrue(warning.called)
            message = warning.call_args[0][0] % warning.call_args[0][1:]
            self.assertIn('server {0}:'.format(self.shared_id), message)
            self.assertIn('SSH tunnel', message)
            return

        self.assertIsInstance(pexec, ServerPasswordExec)
        self.assertFalse(warning.called)
        self.assertEqual(pexec.name, self.own or 'vault')
        effective = self.owner if self.user is None else self.user
        if self.support and effective['use_ssh_tunnel']:
            self.assertEqual(pexec.env['PGADMIN_PASSEXEC_TUNNEL_HOST'],
                             effective['tunnel_host'])
            self.assertEqual(pexec.env['PGADMIN_PASSEXEC_TUNNEL_PORT'],
                             str(effective['tunnel_port'] or 22))
        else:
            self.assertEqual(pexec.env['PGADMIN_PASSEXEC_TUNNEL_HOST'], '')
            self.assertEqual(pexec.env['PGADMIN_PASSEXEC_TUNNEL_PORT'], '')
        self.assertFalse(self._changed(pexec))

        # A cached command is rebuilt once the owner moves the server to
        # another tunnel, so it is not kept for a tunnel the owner no
        # longer uses; for the owner the rebuilt command is then the
        # same as before.
        with self.app.app_context():
            server = db.session.get(Server, self.shared_id)
            server.use_ssh_tunnel = 1
            server.tunnel_host = 'new-bastion.example.com'
            server.tunnel_port = 22
            db.session.commit()
        self.assertEqual(self._changed(pexec), self.support)
        rebuilt, _warning = self._build()
        if self.user is None:
            self.assertIsInstance(rebuilt, ServerPasswordExec)
            self.assertEqual(rebuilt.env['PGADMIN_PASSEXEC_TUNNEL_HOST'],
                             'new-bastion.example.com')
        elif self.support:
            self.assertIsNone(rebuilt)

    def tearDown(self):
        with self.app.app_context():
            for obj in reversed(self.created):
                obj = db.session.merge(obj)
                db.session.delete(obj)
            db.session.commit()


class TunnelPortTypeMismatchTestCase(unittest.TestCase):
    """tunnel_port is stored as text in the database (see the 'a68b374fe373'
    and 'a091c9611d20' migrations), so an owner's NULL port and a shared
    user's copy of the same port stored as the text '22' must still compare
    as the same tunnel."""

    def test_null_port_matches_text_22(self):
        owner = _tunnel_key(effective_tunnel(1, 'bastion.example.com', None))
        user = _tunnel_key(effective_tunnel(1, 'bastion.example.com', '22'))
        self.assertEqual(owner, user)

    def test_text_22_matches_int_22(self):
        a = _tunnel_key(effective_tunnel(1, 'bastion.example.com', '22'))
        b = _tunnel_key(effective_tunnel(1, 'bastion.example.com', 22))
        self.assertEqual(a, b)

    def test_text_ports_still_distinguish_different_values(self):
        a = _tunnel_key(effective_tunnel(1, 'bastion.example.com', '22'))
        b = _tunnel_key(effective_tunnel(1, 'bastion.example.com', '2222'))
        self.assertNotEqual(a, b)
