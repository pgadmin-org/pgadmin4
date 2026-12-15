##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for the paramiko-based SSH forwarder in pgadmin.utils.ssh_tunnel.

Each test runs an in-process paramiko SSH server on an ephemeral port. The
server accepts ``direct-tcpip`` channels and echoes whatever it receives,
recording the destination asked for, so a round trip through the tunnel
shows that the data and the remote address both arrived.
"""

import os
import select
import shutil
import socket
import tempfile
import threading
import time
import types
import unittest
import unittest.mock

import paramiko
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils import ssh_tunnel as ssh_tunnel_module
from pgadmin.utils.ssh_tunnel import SSHTunnel, SSHTunnelError

USERNAME = 'tunneluser'
PASSWORD = 'tunnel-secret'
REMOTE = ('db.example.com', 5432)
DEADLINE = 10

try:
    import paramiko.kex_mlkem as kex_mlkem
    MLKEM_AVAILABLE = kex_mlkem.KexMLKEM768X25519.is_available()
except ImportError:
    kex_mlkem = None
    MLKEM_AVAILABLE = False


def make_ed25519_key_file(directory, name, password=None):
    """Write a new Ed25519 private key in OpenSSH format; return the
    paramiko key and the path."""
    private = ed25519.Ed25519PrivateKey.generate()
    # One bcrypt round keeps the test fast; the default 16 take ~0.7s.
    encryption = serialization.PrivateFormat.OpenSSH.encryption_builder() \
        .kdf_rounds(1).build(password.encode()) \
        if password else serialization.NoEncryption()
    path = os.path.join(directory, name)
    with open(path, 'wb') as f:
        f.write(private.private_bytes(serialization.Encoding.PEM,
                                      serialization.PrivateFormat.OpenSSH,
                                      encryption))
    return paramiko.Ed25519Key.from_private_key_file(path,
                                                     password=password), path


class _ServerInterface(paramiko.ServerInterface):
    def __init__(self, server):
        self.server = server

    def get_allowed_auths(self, username):
        return 'password,publickey'

    def check_auth_password(self, username, password):
        if username == USERNAME and password == PASSWORD:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_auth_publickey(self, username, key):
        if username == USERNAME and self.server.authorised_key is not None \
                and key == self.server.authorised_key:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_channel_direct_tcpip_request(self, chanid, origin,
                                           destination):
        self.server.destinations.append(destination)
        return paramiko.OPEN_SUCCEEDED


class SSHTestServer:
    """A paramiko SSH server on 127.0.0.1 with an ephemeral port."""

    host_key = paramiko.ECDSAKey.generate()

    def __init__(self, authorised_key=None):
        self.authorised_key = authorised_key
        self.destinations = []
        self.transports = []
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.bind(('127.0.0.1', 0))
        self._listener.listen(8)
        self.port = self._listener.getsockname()[1]
        self._wake_r, self._wake_w = socket.socketpair()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while True:
            readable, _, _ = select.select([self._listener, self._wake_r],
                                           [], [])
            if self._wake_r in readable:
                return
            sock, _ = self._listener.accept()
            transport = paramiko.Transport(sock)
            transport.add_server_key(self.host_key)
            self.transports.append(transport)
            threading.Thread(target=self._serve_transport,
                             args=(transport,), daemon=True).start()

    def _serve_transport(self, transport):
        try:
            transport.start_server(server=_ServerInterface(self))
        except (paramiko.SSHException, EOFError, OSError):
            return
        while transport.is_active():
            channel = transport.accept(timeout=1)
            if channel is not None:
                threading.Thread(target=self._echo, args=(channel,),
                                 daemon=True).start()

    @staticmethod
    def _echo(channel):
        try:
            while True:
                data = channel.recv(1024)
                if not data:
                    break
                channel.sendall(data)
            channel.close()
        except (EOFError, OSError):
            # The tunnel end went away first.
            pass

    def close(self):
        self._wake_w.send(b'x')
        self._thread.join(DEADLINE)
        for transport in self.transports:
            transport.close()
        for sock in (self._listener, self._wake_r, self._wake_w):
            sock.close()


def isolated_tunnel(server, **kwargs):
    """A tunnel that uses none of the ambient credentials of the account
    running the tests: no agent, no ~/.ssh keys and no ~/.ssh/config."""
    options = dict(username=USERNAME, allow_agent=False,
                   host_pkey_directories=[], ssh_config_file=os.devnull,
                   keepalive=0)
    options.update(kwargs)
    return SSHTunnel('127.0.0.1', server.port, *REMOTE, **options)


def round_trip(port, payload=b'SELECT 1;'):
    with socket.create_connection(('127.0.0.1', port),
                                  timeout=DEADLINE) as conn:
        conn.sendall(payload)
        received = b''
        while len(received) < len(payload):
            chunk = conn.recv(1024)
            if not chunk:
                break
            received += chunk
    return received


def wait_for(condition):
    """Poll until condition() is true or the deadline passes."""
    deadline = time.monotonic() + DEADLINE
    while time.monotonic() < deadline:
        if condition():
            return True
        threading.Event().wait(0.01)
    return condition()


class _TunnelFixture:
    """Common fixture: a test SSH server and a temporary directory."""

    def setUp(self):
        unittest.TestCase.setUp(self)
        self.tmpdir = tempfile.mkdtemp()
        self.server = None
        self.tunnel = None

    def tearDown(self):
        if self.tunnel is not None:
            self.tunnel.stop()
        if self.server is not None:
            self.server.close()
        shutil.rmtree(self.tmpdir, ignore_errors=True)


class SSHTunnelAuthTestCase(_TunnelFixture, BaseTestGenerator):
    """Data makes the round trip with each supported credential."""

    scenarios = [
        ('Password authentication', dict(auth='password')),
        ('Ed25519 identity file', dict(auth='key')),
        ('Encrypted Ed25519 identity file with passphrase',
         dict(auth='encrypted_key')),
        ('Default id_ed25519 in a key directory', dict(auth='key_dir')),
        ('IdentityFile and HostName from an ssh config file',
         dict(auth='ssh_config')),
    ]

    def runTest(self):
        options = {}
        if self.auth == 'password':
            self.server = SSHTestServer()
            options['password'] = PASSWORD
        elif self.auth == 'key':
            key, path = make_ed25519_key_file(self.tmpdir, 'id_test')
            self.server = SSHTestServer(authorised_key=key)
            options['pkey_file'] = path
        elif self.auth == 'encrypted_key':
            key, path = make_ed25519_key_file(self.tmpdir, 'id_test',
                                              password='phrase')
            self.server = SSHTestServer(authorised_key=key)
            options.update(pkey_file=path, pkey_password='phrase')
        elif self.auth == 'key_dir':
            key, _ = make_ed25519_key_file(self.tmpdir, 'id_ed25519')
            self.server = SSHTestServer(authorised_key=key)
            options['host_pkey_directories'] = [self.tmpdir]
        else:
            key, path = make_ed25519_key_file(self.tmpdir, 'id_cfg')
            # paramiko replaces every '~' in IdentityFile with the home
            # directory, and Windows runners' temporary directory is an
            # 8.3 short name such as C:\\Users\\RUNNER~1, so use the
            # long form of the path when the path as given has one.
            if '~' in path:
                path = os.path.realpath(path)
            if '~' in path:
                self.skipTest('The temporary directory has a ~ in its '
                              'name, which IdentityFile cannot express.')
            self.server = SSHTestServer(authorised_key=key)
            config_file = os.path.join(self.tmpdir, 'config')
            with open(config_file, 'w') as f:
                f.write('Host tunnel-alias\n'
                        '    HostName 127.0.0.1\n'
                        '    User {0}\n'
                        '    IdentityFile {1}\n'.format(USERNAME, path))
            options.update(ssh_config_file=config_file, username=None)

        self.tunnel = isolated_tunnel(self.server, **options)
        if self.auth == 'ssh_config':
            self.tunnel.ssh_host = 'tunnel-alias'
        self.tunnel.start()

        self.assertTrue(self.tunnel.is_active)
        self.assertEqual(self.tunnel.local_bind_host, '127.0.0.1')
        self.assertEqual(round_trip(self.tunnel.local_bind_port),
                         b'SELECT 1;')
        self.assertEqual(self.server.destinations, [REMOTE])


class SSHTunnelFailureTestCase(_TunnelFixture, BaseTestGenerator):
    """Every failure to start is reported as SSHTunnelError."""

    scenarios = [
        ('Wrong password', dict(failure='password')),
        ('Key the server does not accept', dict(failure='key')),
        ('No credential at all', dict(failure='none')),
        ('Missing identity file and no other credential',
         dict(failure='missing_key')),
        ('Nothing listening on the SSH port', dict(failure='refused')),
    ]

    def runTest(self):
        self.server = SSHTestServer()
        options = {}
        if self.failure == 'password':
            options['password'] = 'wrong'
        elif self.failure == 'key':
            _, path = make_ed25519_key_file(self.tmpdir, 'id_test')
            options['pkey_file'] = path
        elif self.failure == 'missing_key':
            options['pkey_file'] = os.path.join(self.tmpdir, 'absent')
        elif self.failure == 'refused':
            # A valid credential, so that it is the connection that fails.
            options['password'] = PASSWORD

        self.tunnel = isolated_tunnel(self.server, **options)
        if self.failure == 'refused':
            closed = socket.socket()
            closed.bind(('127.0.0.1', 0))
            self.tunnel.ssh_port = closed.getsockname()[1]
            closed.close()

        with self.assertRaises(SSHTunnelError) as ctx:
            self.tunnel.start()
        if self.failure == 'none':
            self.assertIn('No password or public key available',
                          str(ctx.exception))
        elif self.failure == 'refused':
            self.assertIn('Could not connect to gateway', str(ctx.exception))
        self.assertFalse(self.tunnel.is_active)
        with self.assertRaises(SSHTunnelError):
            self.tunnel.local_bind_port


class SSHTunnelServerModeIsolationTestCase(_TunnelFixture,
                                           BaseTestGenerator):
    """With the server mode arguments, the keys and ssh config of the
    account pgAdmin runs as are not used, even though the server would
    accept them. Without those arguments (desktop mode) they are."""

    scenarios = [
        ('Server mode, no credential', dict(
            isolated=True, options={},
            message='No password or public key available')),
        ('Server mode, wrong password', dict(
            isolated=True, options=dict(password='wrong'), message=None)),
        ('Desktop mode uses the account\'s default key', dict(
            isolated=False, options={}, message=None)),
    ]

    def runTest(self):
        home = os.path.join(self.tmpdir, 'home')
        ssh_dir = os.path.join(home, '.ssh')
        os.makedirs(ssh_dir)
        key, _ = make_ed25519_key_file(ssh_dir, 'id_ed25519')
        with open(os.path.join(ssh_dir, 'config'), 'w') as f:
            f.write('Host *\n    User {0}\n'.format(USERNAME))
        self.server = SSHTestServer(authorised_key=key)

        environ = {'HOME': home, 'USERPROFILE': home}
        with unittest.mock.patch.dict(os.environ, environ):
            if self.isolated:
                self.tunnel = isolated_tunnel(self.server, **self.options)
            else:
                # The default key directory and ssh config file; the user
                # name comes from ~/.ssh/config.
                self.tunnel = SSHTunnel('127.0.0.1', self.server.port,
                                        *REMOTE, allow_agent=False,
                                        keepalive=0, **self.options)
            if self.isolated:
                with self.assertRaises(SSHTunnelError) as ctx:
                    self.tunnel.start()
                if self.message:
                    self.assertIn(self.message, str(ctx.exception))
                self.assertFalse(self.tunnel.is_active)
            else:
                self.tunnel.start()
                self.assertEqual(round_trip(self.tunnel.local_bind_port),
                                 b'SELECT 1;')


class SSHTunnelNoAgentTestCase(_TunnelFixture, BaseTestGenerator):
    """With allow_agent=False the SSH agent is never even contacted."""

    def runTest(self):
        self.server = SSHTestServer()
        self.tunnel = isolated_tunnel(self.server, password=PASSWORD)
        with unittest.mock.patch.object(paramiko, 'Agent') as agent:
            self.tunnel.start()
        agent.assert_not_called()
        self.assertTrue(self.tunnel.is_active)


@unittest.skipUnless(MLKEM_AVAILABLE,
                     'paramiko.kex_mlkem is not available')
class SSHTunnelKexLogTestCase(_TunnelFixture, BaseTestGenerator):
    """The debug log says whether the ML-KEM key exchange was offered."""

    def runTest(self):
        self.server = SSHTestServer()
        self.tunnel = isolated_tunnel(self.server, password=PASSWORD)
        with self.assertLogs(self.tunnel.logger, level='DEBUG') as logs:
            self.tunnel.start()
        line = [m for m in logs.output if 'ML-KEM' in m]
        self.assertEqual(len(line), 1, logs.output)
        self.assertIn('available: True', line[0])
        self.assertIn('mlkem768x25519-sha256 offered: True', line[0])


class SSHTunnelStopTestCase(_TunnelFixture, BaseTestGenerator):
    """stop() closes the listener, open connections and the transport."""

    def runTest(self):
        self.server = SSHTestServer()
        self.tunnel = isolated_tunnel(self.server, password=PASSWORD)
        self.tunnel.start()
        port = self.tunnel.local_bind_port

        open_conn = socket.create_connection(('127.0.0.1', port),
                                             timeout=DEADLINE)
        self.addCleanup(open_conn.close)
        open_conn.sendall(b'x')
        self.assertEqual(open_conn.recv(1), b'x')

        self.tunnel.stop()
        self.assertFalse(self.tunnel.is_active)
        with self.assertRaises(ConnectionRefusedError):
            socket.create_connection(('127.0.0.1', port), timeout=DEADLINE)
        # The forwarded connection is closed too.
        self.assertEqual(open_conn.recv(1), b'')
        # Stopping again is harmless.
        self.tunnel.stop()


class SSHTunnelHighDescriptorTestCase(_TunnelFixture, BaseTestGenerator):
    """The tunnel works when its sockets are numbered 1024 or above, which
    select.select() cannot wait on."""

    def runTest(self):
        try:
            import resource
        except ImportError:
            self.skipTest('resource is not available on this platform')
        if not hasattr(os, 'pipe'):
            self.skipTest('os.pipe is not available on this platform')
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        wanted = 2048
        if hard != resource.RLIM_INFINITY and hard < wanted:
            self.skipTest('The open file limit is below {0}'.format(wanted))
        if soft != resource.RLIM_INFINITY and soft < wanted:
            resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, hard))
            self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE,
                            (soft, hard))

        self.server = SSHTestServer()
        # Use up the descriptors below 1024 so that the tunnel's are above.
        fillers = []

        def close_fillers():
            for fd in fillers:
                os.close(fd)
        self.addCleanup(close_fillers)
        while True:
            fd = os.open(os.devnull, os.O_RDONLY)
            if fd >= 1024:
                os.close(fd)
                break
            fillers.append(fd)

        self.tunnel = isolated_tunnel(self.server, password=PASSWORD)
        self.tunnel.start()
        self.assertGreaterEqual(self.tunnel._listener.fileno(), 1024)
        self.assertEqual(round_trip(self.tunnel.local_bind_port),
                         b'SELECT 1;')
        self.assertTrue(self.tunnel.is_active)


class SSHTunnelResourceExhaustionTestCase(_TunnelFixture,
                                          BaseTestGenerator):
    """Running out of descriptors fails start(); running out of threads
    refuses one connection without closing the listener."""

    scenarios = [
        ('No descriptor for the selector', dict(failure='selector')),
        ('No thread for a forwarded connection', dict(failure='thread')),
    ]

    def runTest(self):
        self.server = SSHTestServer()
        self.tunnel = isolated_tunnel(self.server, password=PASSWORD)
        if self.failure == 'selector':
            with unittest.mock.patch.object(
                    ssh_tunnel_module.selectors, 'DefaultSelector',
                    side_effect=OSError(24, 'Too many open files')):
                with self.assertRaises(SSHTunnelError):
                    self.tunnel.start()
            self.assertFalse(self.tunnel.is_active)
            self.assertIsNone(self.tunnel._listener)
            return

        self.tunnel.start()
        failed = []

        class FailOnceThread(threading.Thread):
            def start(self):
                if not failed:
                    failed.append(True)
                    raise RuntimeError("can't start new thread")
                super().start()

        fake_threading = types.SimpleNamespace(
            Thread=FailOnceThread, current_thread=threading.current_thread)
        with unittest.mock.patch.object(ssh_tunnel_module, 'threading',
                                        fake_threading):
            port = self.tunnel.local_bind_port
            # The refused connection is closed without any data.
            with socket.create_connection(('127.0.0.1', port),
                                          timeout=DEADLINE) as refused:
                self.assertEqual(refused.recv(1), b'')
            self.assertEqual(round_trip(port), b'SELECT 1;')
        self.assertEqual(failed, [True])


class SSHTunnelTransportLostTestCase(_TunnelFixture, BaseTestGenerator):
    """When the SSH connection drops, is_active turns False and the
    listener stops accepting connections."""

    def runTest(self):
        self.server = SSHTestServer()
        self.tunnel = isolated_tunnel(self.server, password=PASSWORD)
        self.tunnel.start()
        port = self.tunnel.local_bind_port

        for transport in self.server.transports:
            transport.close()

        self.assertTrue(wait_for(lambda: not self.tunnel.is_active))
        # The bound port is recorded at start(), so it can still be read
        # once the transport has gone.
        self.assertEqual(self.tunnel.local_bind_port, port)

        def refused():
            try:
                socket.create_connection(('127.0.0.1', port),
                                         timeout=DEADLINE).close()
            except ConnectionRefusedError:
                return True
            return False
        self.assertTrue(wait_for(refused))


@unittest.skipUnless(MLKEM_AVAILABLE,
                     'paramiko.kex_mlkem is not available')
class SSHTunnelKexTestCase(_TunnelFixture, BaseTestGenerator):
    """The post-quantum hybrid key exchange is offered first, and is the
    one agreed with a server that supports it."""

    def runTest(self):
        self.server = SSHTestServer()
        self.tunnel = isolated_tunnel(self.server, password=PASSWORD)
        with self.assertLogs('paramiko.transport', level='DEBUG') as logs:
            self.tunnel.start()

        offered = self.tunnel._transport.get_security_options().kex
        self.assertEqual(offered[0], 'mlkem768x25519-sha256')
        # paramiko logs the algorithm it agreed on, then drops the engine.
        self.assertIn('Kex: mlkem768x25519-sha256',
                      [r.getMessage() for r in logs.records])
