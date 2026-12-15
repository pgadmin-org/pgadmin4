##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A small SSH local port forwarder built directly on paramiko.

It replaces the third-party ``sshtunnel`` package (#10400). Its handling of
credentials, ``~/.ssh/config`` and host keys deliberately follows what
``sshtunnel.SSHTunnelForwarder`` 0.5.1 did for the arguments pgAdmin passed
to it, so that moving to this module does not change who can authenticate
with what; the places where it intentionally differs are commented inline.

One paramiko Transport carries one tunnel. The forwarder listens on
127.0.0.1 on an ephemeral port, and every connection accepted there opens a
``direct-tcpip`` channel to the remote address, with a thread copying bytes
in both directions until either side closes.
"""

import getpass
import logging
import os
import selectors
import socket
import threading

# paramiko is not imported here. It costs about 50ms at application start,
# and most starts never open an SSH tunnel, so each function that needs
# it imports it itself; only the first of those imports pays the cost.
# This also keeps SSHTunnelError importable without paramiko.

#: Path of the OpenSSH client configuration read by default (desktop mode).
SSH_CONFIG_FILE = os.path.join('~', '.ssh', 'config')
#: Directory searched for default ``id_*`` keys by default (desktop mode).
DEFAULT_SSH_DIRECTORY = os.path.join('~', '.ssh')

#: Seconds allowed for the TCP connection to the SSH server.
CONNECT_TIMEOUT = 30
#: Seconds allowed for the server's SSH protocol banner to arrive. paramiko
#: defaults to 15, which slow or busy servers can exceed ("Error reading SSH
#: protocol banner").
BANNER_TIMEOUT = 30
#: Seconds allowed for the key exchange to complete.
HANDSHAKE_TIMEOUT = 30
#: Seconds allowed for the server to answer an authentication request.
AUTH_TIMEOUT = 30
#: Seconds allowed for the server to open a forwarded channel (sshtunnel's
#: TUNNEL_TIMEOUT).
CHANNEL_TIMEOUT = 10
#: How often, in seconds, the listener checks that the transport is still
#: up, so that a dead tunnel stops accepting connections by itself.
_LISTENER_POLL = 1.0
#: Bytes read per call when copying data through the tunnel.
_BUFFER_SIZE = 16384

_LOCAL_BIND_HOST = '127.0.0.1'


def _key_types():
    """Return the (name, key class) pairs pgAdmin tries, in sshtunnel's order.

    Each is searched for as ``id_<name>`` in the key directories, and tried
    in turn when reading an identity file. DSA keys are only possible with a
    paramiko that still has DSSKey (removed in 4.0).
    """
    import paramiko  # Deferred: see the note at the top of the module.

    key_types = [('rsa', paramiko.RSAKey), ('ecdsa', paramiko.ECDSAKey)]
    if hasattr(paramiko, 'DSSKey'):
        key_types.append(('dsa', paramiko.DSSKey))
    key_types.append(('ed25519', paramiko.Ed25519Key))
    return key_types


_module_logger = logging.getLogger(__name__)


class SSHTunnelError(Exception):
    """Any failure to set up, or use, an SSH tunnel."""


def _close_channel(channel):
    """Close a channel, ignoring a transport that is already gone."""
    import paramiko  # Deferred: see the note at the top of the module.

    try:
        channel.close()
    except (EOFError, OSError, paramiko.SSHException):
        pass


def _read_private_key_file(pkey_file, password, logger, key_classes=None):
    """Load a private key, trying each supported type in turn.

    Matches sshtunnel's ``read_private_key_file``: a key that needs a
    password which was not supplied stops the search, a key that does not
    parse as one type is retried as the next, and None means it could not
    be loaded.
    """
    import paramiko  # Deferred: see the note at the top of the module.

    for key_class in key_classes or [k for _, k in _key_types()]:
        try:
            key = key_class.from_private_key_file(pkey_file,
                                                  password=password)
            logger.debug('Private key file %s loaded as %s',
                         pkey_file, key_class.__name__)
            return key
        except paramiko.PasswordRequiredException:
            logger.error('Password is required for key %s', pkey_file)
            return None
        except paramiko.SSHException:
            logger.debug('Private key file %s could not be loaded as %s, '
                         'or the password is wrong',
                         pkey_file, key_class.__name__)
    return None


class SSHTunnel:
    """Forward a local port to ``remote_host:remote_port`` through SSH.

    The arguments correspond to the ``SSHTunnelForwarder`` arguments pgAdmin
    used: ``ssh_username``, ``ssh_password``, ``ssh_pkey``,
    ``ssh_private_key_password``, ``set_keepalive``, ``allow_agent``,
    ``host_pkey_directories`` and ``ssh_config_file``, with the same
    defaults. In server mode the caller must pass ``allow_agent=False``,
    ``host_pkey_directories=[]`` and ``ssh_config_file=os.devnull`` so that
    none of the credentials of the account pgAdmin runs as are used.

    Nothing is read or connected until start(), which raises SSHTunnelError
    on any failure.
    """

    def __init__(self, ssh_host, ssh_port, remote_host, remote_port,
                 username=None, password=None, pkey_file=None,
                 pkey_password=None, allow_agent=True,
                 host_pkey_directories=None,
                 ssh_config_file=SSH_CONFIG_FILE, keepalive=5.0,
                 logger=None, connect_timeout=CONNECT_TIMEOUT,
                 banner_timeout=BANNER_TIMEOUT,
                 handshake_timeout=HANDSHAKE_TIMEOUT,
                 auth_timeout=AUTH_TIMEOUT):
        self.ssh_host = ssh_host
        self.ssh_port = ssh_port
        self.remote_address = (remote_host, remote_port)
        self.username = username
        self.password = password
        self.pkey_file = pkey_file
        self.pkey_password = pkey_password
        self.allow_agent = allow_agent
        self.host_pkey_directories = host_pkey_directories
        self.ssh_config_file = ssh_config_file
        self.keepalive = keepalive
        self.logger = logger or _module_logger
        self.connect_timeout = connect_timeout
        self.banner_timeout = banner_timeout
        self.handshake_timeout = handshake_timeout
        self.auth_timeout = auth_timeout

        self._transport = None
        self._listener = None
        self._wake_r = None
        self._wake_w = None
        self._selector = None
        self._accept_thread = None
        self._lock = threading.Lock()
        self._connections = set()
        self._stopping = threading.Event()
        self._started = False
        self._local_port = None

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @property
    def is_active(self):
        """True whilst the SSH transport is up (sshtunnel's is_active)."""
        transport = self._transport
        return transport is not None and transport.is_active()

    @property
    def local_bind_host(self):
        return _LOCAL_BIND_HOST

    @property
    def local_bind_port(self):
        """The local port that forwards to the remote address."""
        port = self._local_port
        if not self._started or port is None:
            raise SSHTunnelError(
                'The SSH tunnel is not started. Call start() first.')
        return port

    def start(self):
        """Connect, authenticate and start listening on the local port."""
        if self._started:
            self.logger.warning('The SSH tunnel is already started.')
            return
        self._stopping.clear()
        try:
            self._transport = self._connect_to_gateway()
            self._open_listener()
            self._local_port = self._listener.getsockname()[1]
        except Exception as e:
            self._teardown()
            if isinstance(e, SSHTunnelError):
                raise
            raise SSHTunnelError(str(e) or e.__class__.__name__) from e

        port = self._local_port
        self._accept_thread = threading.Thread(
            target=self._accept_loop, name='SSHTunnel-{0}'.format(port),
            daemon=True)
        self._started = True
        try:
            self._accept_thread.start()
        except RuntimeError as e:
            # No thread can be started: nothing would accept connections.
            self._accept_thread = None
            self._teardown()
            raise SSHTunnelError(
                'Could not start the SSH tunnel: {0}'.format(e)) from e
        self.logger.info('SSH tunnel open: %s:%s <> %s:%s',
                         _LOCAL_BIND_HOST, port, *self.remote_address)

    def stop(self):
        """Close the listener, every forwarded connection and the transport.

        Safe to call more than once, and on a tunnel whose transport has
        already died.
        """
        self._stopping.set()
        self._wake()
        thread = self._accept_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5)
        self._teardown()
        self.logger.debug('SSH tunnel to %s:%s closed', self.ssh_host,
                          self.ssh_port)

    # ------------------------------------------------------------------
    # Settings and credentials
    # ------------------------------------------------------------------

    def _read_ssh_config(self):
        """Apply ``ssh_config_file`` the way sshtunnel did.

        Returns (host, port, username, pkey_file, proxy_command,
        compression). Values the caller passed win over the file, except
        HostName, which always replaces the host. An unreadable file is
        skipped with a warning; any other error while applying it is
        logged and leaves the values applied before it, as sshtunnel's
        ``return`` inside ``finally`` did.
        """
        # Deferred (see the note at the top of the module), and outside the
        # try below so that a missing paramiko is not mistaken for a bad
        # configuration file.
        import paramiko

        host = self.ssh_host
        port = self.ssh_port
        username = self.username
        pkey_file = self.pkey_file
        proxy_command = None
        compression = None

        if self.ssh_config_file:
            try:
                ssh_config = paramiko.SSHConfig()
                with open(os.path.expanduser(self.ssh_config_file)) as f:
                    ssh_config.parse(f)
                info = ssh_config.lookup(host)
                username = username or info.get('user')
                pkey_file = pkey_file or info.get('identityfile', [None])[0]
                host = info.get('hostname')
                port = port or info.get('port')
                proxy_command = info.get('proxycommand')
                compression = info.get('compression', '').upper() == 'YES'
            except IOError:
                self.logger.warning(
                    'Could not read SSH configuration file: %s',
                    self.ssh_config_file)
            except Exception as e:
                self.logger.warning(
                    'Could not apply SSH configuration file %s: %s',
                    self.ssh_config_file, e)
        else:
            self.logger.info('Skipping loading of ssh configuration file')

        return (host, int(port) if port else 22,
                username or getpass.getuser(), pkey_file, proxy_command,
                compression)

    def _load_keys(self, pkey_file, agent):
        """Return the keys to try, in sshtunnel's order of preference.

        The identity file comes first, then the agent's keys, then the
        ``id_*`` keys found in each of ``host_pkey_directories``
        (``~/.ssh`` when None).
        """
        keys = []
        if agent is not None:
            keys.extend(agent.get_keys())
            self.logger.info('%d keys loaded from agent', len(keys))

        directories = self.host_pkey_directories
        if directories is None:
            directories = [DEFAULT_SSH_DIRECTORY]
        for directory in directories:
            for name, key_class in _key_types():
                path = os.path.expanduser(
                    os.path.join(directory, 'id_{0}'.format(name)))
                try:
                    if os.path.isfile(path):
                        key = _read_private_key_file(path, None, self.logger,
                                                     [key_class])
                        if key is not None:
                            keys.append(key)
                except (OSError, ValueError) as e:
                    # sshtunnel only caught OSError here; skipping any
                    # unreadable default key is kinder than failing on it.
                    self.logger.warning(
                        'Private key file %s check error: %s', path, e)

        if pkey_file:
            path = os.path.expanduser(pkey_file)
            if os.path.exists(path):
                key = _read_private_key_file(
                    path, self.pkey_password or self.password, self.logger)
                if key is not None:
                    keys.insert(0, key)
            else:
                self.logger.warning('Private key file not found: %s',
                                    pkey_file)

        self.logger.info('%d key(s) loaded', len(keys))
        return keys

    # ------------------------------------------------------------------
    # SSH connection
    # ------------------------------------------------------------------

    def _new_transport(self, host, port, proxy_command, compression):
        import paramiko  # Deferred: see the note at the top of the module.

        if proxy_command:
            # sshtunnel built one ProxyCommand and reused it for every
            # attempt, so after a failed key the next attempt had a dead
            # pipe; start a fresh one each time.
            self.logger.debug('Connecting via proxy: %s', proxy_command)
            sock = paramiko.ProxyCommand(proxy_command)
        else:
            sock = socket.create_connection((host, port),
                                            timeout=self.connect_timeout)
        try:
            transport = paramiko.Transport(sock)
        except Exception:
            sock.close()
            raise
        transport.banner_timeout = self.banner_timeout
        transport.handshake_timeout = self.handshake_timeout
        transport.auth_timeout = self.auth_timeout
        transport.set_keepalive(int(self.keepalive or 0))
        transport.use_compression(compress=bool(compression))
        transport.daemon = True
        return transport

    def _connect_to_gateway(self):
        """Authenticate, trying each key and then the password.

        As in sshtunnel, every attempt uses a new connection, an
        authentication failure moves on to the next credential, and any
        other error ends the attempts. The server's host key is not
        verified (``hostkey=None``), which is what sshtunnel did when no
        ``ssh_host_key`` was given, and pgAdmin never gave one.
        """
        import paramiko  # Deferred: see the note at the top of the module.

        host, port, username, pkey_file, proxy_command, compression = \
            self._read_ssh_config()
        self.logger.info("Connecting to gateway: %s:%s as user '%s'",
                         host, port, username)

        agent = None
        if self.allow_agent:
            try:
                agent = paramiko.Agent()
            except paramiko.SSHException as e:
                self.logger.warning('Could not use the SSH agent: %s', e)
        try:
            keys = self._load_keys(pkey_file, agent)
            if not self.password and not keys:
                raise SSHTunnelError('No password or public key available!')

            attempts = [dict(pkey=k) for k in keys]
            if self.password:
                attempts.append(dict(password=self.password))
            last_error = None
            for credential in attempts:
                if 'pkey' in credential:
                    self.logger.debug(
                        'Trying to log in with key: %s %s',
                        credential['pkey'].get_name(),
                        credential['pkey'].fingerprint)
                else:
                    self.logger.debug('Trying to log in with password')
                transport = None
                try:
                    transport = self._new_transport(host, port,
                                                    proxy_command,
                                                    compression)
                    transport.connect(hostkey=None, username=username,
                                      **credential)
                except paramiko.AuthenticationException as e:
                    self.logger.debug('Authentication error: %s', e)
                    last_error = e
                    if transport is not None:
                        transport.close()
                    continue
                except (paramiko.SSHException, OSError, EOFError) as e:
                    if transport is not None:
                        transport.close()
                    raise SSHTunnelError(
                        'Could not connect to gateway {0}:{1} : {2}'.format(
                            host, port, e)) from e
                if transport.is_active() and transport.is_authenticated():
                    self._log_server_key(transport)
                    self._log_kex_support(transport)
                    return transport
                transport.close()

            raise SSHTunnelError(
                'Could not establish session to SSH gateway {0}:{1}{2}'.format(
                    host, port,
                    ': {0}'.format(last_error) if last_error else ''))
        finally:
            if agent is not None:
                # Signing with agent keys is only needed to authenticate.
                agent.close()

    def _log_kex_support(self, transport):
        # paramiko discards the agreed kex once the keys are switched, so
        # report what was offered instead.
        if not self.logger.isEnabledFor(logging.DEBUG):
            return
        try:
            from paramiko.kex_mlkem import KexMLKEM768X25519
            available = KexMLKEM768X25519.is_available()
        except ImportError:
            available = False
        self.logger.debug(
            'ML-KEM hybrid key exchange available: %s; '
            'mlkem768x25519-sha256 offered: %s', available,
            'mlkem768x25519-sha256' in
            transport.get_security_options().kex)

    def _log_server_key(self, transport):
        if not self.logger.isEnabledFor(logging.DEBUG):
            return
        key = transport.get_remote_server_key()
        self.logger.debug('Server host key %s %s (not verified)',
                          key.get_name(), key.fingerprint)

    # ------------------------------------------------------------------
    # Forwarding
    # ------------------------------------------------------------------

    def _open_listener(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind((_LOCAL_BIND_HOST, 0))
            listener.listen(socket.SOMAXCONN)
        except OSError:
            listener.close()
            raise
        self._listener = listener
        self._wake_r, self._wake_w = socket.socketpair()
        # A selector rather than select.select(), which cannot wait on a
        # descriptor numbered 1024 or above. It is made here, not in the
        # accept thread, so that running out of descriptors fails start().
        self._selector = selectors.DefaultSelector()
        self._selector.register(listener, selectors.EVENT_READ)
        self._selector.register(self._wake_r, selectors.EVENT_READ)

    def _wake(self):
        wake_w = self._wake_w
        if wake_w is not None:
            try:
                wake_w.send(b'x')
            except OSError:
                pass

    def _accept_loop(self):
        listener = self._listener
        selector = self._selector
        try:
            while not self._stopping.is_set():
                if not self.is_active:
                    self.logger.info('SSH transport to %s:%s is down; '
                                     'closing the tunnel',
                                     self.ssh_host, self.ssh_port)
                    break
                try:
                    events = selector.select(_LISTENER_POLL)
                except (OSError, ValueError):
                    break
                if not any(key.fileobj is listener for key, _ in events):
                    continue
                try:
                    client, peer = listener.accept()
                except OSError:
                    break
                try:
                    threading.Thread(target=self._forward,
                                     args=(client, peer),
                                     name='SSHTunnel-{0}'.format(peer[1]),
                                     daemon=True).start()
                except RuntimeError as e:
                    # Out of threads: refuse this connection only, and
                    # keep accepting.
                    self.logger.error('Could not forward a connection '
                                      'from %s:%s: %s', *peer, e)
                    client.close()
        except (AttributeError, OSError, ValueError):
            # stop() closed the selector, listener or wake socket first.
            pass
        finally:
            if not self._stopping.is_set():
                # The transport died: stop accepting connections nobody
                # can serve. stop() still tidies up the rest.
                self._close_listener()

    def _forward(self, client, peer):
        transport = self._transport
        try:
            channel = transport.open_channel(
                'direct-tcpip', self.remote_address, peer,
                timeout=CHANNEL_TIMEOUT)
        except Exception as e:
            self.logger.error('Could not open an SSH channel to %s:%s: %s',
                              *self.remote_address, e)
            client.close()
            if not self.is_active:
                # Let the listener notice now rather than at its next poll.
                self._wake()
            return

        with self._lock:
            if self._stopping.is_set():
                _close_channel(channel)
                client.close()
                return
            self._connections.add((client, channel))
        self.logger.debug('Forwarding %s:%s to %s:%s', *peer,
                          *self.remote_address)
        try:
            self._pump(client, channel)
        except OSError:
            # A reset from either end simply ends the connection.
            pass
        except Exception as e:
            self.logger.debug('Forwarded connection error: %r', e)
        finally:
            with self._lock:
                self._connections.discard((client, channel))
            _close_channel(channel)
            client.close()

    @staticmethod
    def _pump(client, channel):
        with selectors.DefaultSelector() as selector:
            selector.register(client, selectors.EVENT_READ)
            selector.register(channel, selectors.EVENT_READ)
            while True:
                ready = [key.fileobj for key, _ in selector.select()]
                if client in ready:
                    data = client.recv(_BUFFER_SIZE)
                    if not data:
                        return
                    channel.sendall(data)
                if channel in ready:
                    data = channel.recv(_BUFFER_SIZE)
                    if not data:
                        return
                    client.sendall(data)

    # ------------------------------------------------------------------
    # Teardown
    # ------------------------------------------------------------------

    def _close_listener(self):
        with self._lock:
            listener, self._listener = self._listener, None
        if listener is not None:
            listener.close()

    def _teardown(self):
        self._close_listener()
        with self._lock:
            connections = list(self._connections)
            self._connections.clear()
            wake_r, wake_w = self._wake_r, self._wake_w
            self._wake_r = self._wake_w = None
            selector, self._selector = self._selector, None
            transport, self._transport = self._transport, None
        for client, channel in connections:
            # Shutting the socket down wakes the copying thread's select().
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            _close_channel(channel)
        if selector is not None:
            selector.close()
        for sock in (wake_r, wake_w):
            if sock is not None:
                sock.close()
        if transport is not None:
            transport.close()
        self._accept_thread = None
        self._started = False
        self._local_port = None
