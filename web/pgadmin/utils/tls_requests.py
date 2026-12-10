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

import ssl

import requests
from requests.adapters import HTTPAdapter

from pgadmin.utils.tls import apply_tls_settings, create_ssl_context


def _unverified_context():
    """Return a context that skips verification but applies the TLS
    settings, for requests made with verify=False."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return apply_tls_settings(context)


def _custom_ca_context():
    """
    Return a verifying context with no CA certificates loaded, for requests
    whose verify is a CA bundle path. urllib3 loads that bundle (ca_certs or
    ca_cert_dir) into it, so only the given bundle is trusted rather than
    the bundle being added to get_ca_file().
    """
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    return apply_tls_settings(context)


class TLSAdapter(HTTPAdapter):
    """An HTTPAdapter whose connections honour the TLS settings."""

    def __init__(self, *args, **kwargs):
        # Contexts are built once (per CA path for custom bundles) because
        # the context is part of urllib3's pool key.
        self._tls_context = create_ssl_context()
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
                context = _custom_ca_context()
                self._custom_ca_contexts[verify] = context
            pool_kwargs['ssl_context'] = context
        else:
            pool_kwargs['ssl_context'] = self._tls_context
        return host_params, pool_kwargs


def mount_tls_adapter(session):
    """Make an existing requests session use TLSAdapter for HTTPS."""
    session.mount('https://', TLSAdapter())
    return session


def create_session():
    """Return a new requests session that honours the TLS settings."""
    return mount_tls_adapter(requests.Session())
