##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Make the requests library honour TLS_MIN_VERSION and TLS_GROUPS.

requests only takes a CA bundle path or a boolean for verification, so the
settings are applied through a transport adapter that gives urllib3 a
context with those settings applied. This is a separate module so that
pgadmin.utils.tls stays importable without requests.
"""

import os
import ssl

import requests
import urllib3
from requests.adapters import HTTPAdapter
from urllib3 import ProxyManager

from pgadmin.utils.tls import apply_tls_settings, create_ssl_context

# urllib3 1.x (Python 3.9) does no hostname check of its own on a context
# given for an https:// proxy, so the proxy keeps urllib3's context there.
_PROXY_CONTEXT_SUPPORTED = int(urllib3.__version__.split('.')[0]) >= 2


def _hostname_checked_by_urllib3(context):
    """
    Leave the hostname check of a verifying context to urllib3, which does
    it after the handshake whenever the context does not. With
    check_hostname on, urllib3 1.x fails every connection to an IP address
    host, because it sends no SNI for one and ssl then refuses to check the
    hostname.
    """
    context.check_hostname = False
    return context


def _unverified_context():
    """Return a context that skips verification but applies the TLS
    settings, for requests made with verify=False."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return apply_tls_settings(context)


def _custom_ca_context(ca_path):
    """
    Return a verifying context that trusts only the given CA bundle file or
    directory, for requests whose verify is a CA bundle path, rather than
    adding the bundle to get_ca_file(). The bundle is loaded here so that
    the connection to an https:// proxy, which shares this context, does
    not depend on urllib3 loading it.
    """
    context = _hostname_checked_by_urllib3(
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    context.verify_mode = ssl.CERT_REQUIRED
    # A missing path is left for requests to report as it always has.
    if os.path.isdir(ca_path):
        context.load_verify_locations(capath=ca_path)
    elif os.path.exists(ca_path):
        context.load_verify_locations(cafile=ca_path)
    return apply_tls_settings(context)


class _TLSProxyManager(ProxyManager):
    """
    A ProxyManager for https:// proxies whose TLS connection to the proxy
    uses the same context as the connection to the origin, so it gets the
    same minimum version, groups and verification as that request. By
    default urllib3 builds its own context for the proxy, with its own
    minimum version. urllib3 2 checks the proxy's hostname itself, as it
    does the origin's.
    """

    def connection_from_host(self, host, port=None, scheme='http',
                             pool_kwargs=None):
        context = (pool_kwargs or {}).get('ssl_context')
        if context is not None:
            # The proxy configuration is part of the pool key, so each
            # context gets its own pool.
            pool_kwargs = dict(
                pool_kwargs,
                _proxy_config=self.proxy_config._replace(
                    ssl_context=context))
        return super().connection_from_host(
            host, port=port, scheme=scheme, pool_kwargs=pool_kwargs)


class TLSAdapter(HTTPAdapter):
    """An HTTPAdapter whose connections honour the TLS settings."""

    def __init__(self, *args, **kwargs):
        # Contexts are built once (per CA path for custom bundles) because
        # the context is part of urllib3's pool key.
        self._tls_context = _hostname_checked_by_urllib3(
            create_ssl_context())
        self._unverified_context = _unverified_context()
        self._custom_ca_contexts = {}
        super().__init__(*args, **kwargs)

    def build_connection_pool_key_attributes(self, request, verify,
                                             cert=None):
        host_params, pool_kwargs = \
            super().build_connection_pool_key_attributes(
                request, verify, cert)
        if verify is False:
            # Passed as a context rather than ssl_minimum_version, which
            # urllib3 1.26 does not accept as a pool key.
            pool_kwargs['ssl_context'] = self._unverified_context
        elif isinstance(verify, str):
            context = self._custom_ca_contexts.get(verify)
            if context is None:
                try:
                    context = _custom_ca_context(verify)
                except ssl.SSLError as e:
                    # As requests reports a bundle urllib3 cannot load.
                    raise requests.exceptions.SSLError(e, request=request)
                self._custom_ca_contexts[verify] = context
            pool_kwargs['ssl_context'] = context
        else:
            pool_kwargs['ssl_context'] = self._tls_context
        return host_params, pool_kwargs

    def proxy_manager_for(self, proxy, **proxy_kwargs):
        # requests builds a plain ProxyManager for http(s) proxies; build
        # ours instead for https:// ones, with the same arguments.
        if _PROXY_CONTEXT_SUPPORTED and proxy not in self.proxy_manager \
                and proxy.lower().startswith('https://'):
            self.proxy_manager[proxy] = _TLSProxyManager(
                proxy,
                proxy_headers=self.proxy_headers(proxy),
                num_pools=self._pool_connections,
                maxsize=self._pool_maxsize,
                block=self._pool_block,
                **proxy_kwargs)
        return super().proxy_manager_for(proxy, **proxy_kwargs)


def mount_tls_adapter(session):
    """Make an existing requests session use TLSAdapter for HTTPS."""
    session.mount('https://', TLSAdapter())
    return session


def create_session():
    """Return a new requests session that honours the TLS settings."""
    return mount_tls_adapter(requests.Session())
