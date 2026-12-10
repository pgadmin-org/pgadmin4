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
settings are applied through a transport adapter that gives urllib3 the
context from pgadmin.utils.tls.create_ssl_context(). This is a separate
module so that pgadmin.utils.tls stays importable without requests.
"""

import requests
from requests.adapters import HTTPAdapter

from pgadmin.utils.tls import create_ssl_context, get_tls_min_version


class TLSAdapter(HTTPAdapter):
    """An HTTPAdapter whose connections use create_ssl_context()."""

    def __init__(self, *args, **kwargs):
        # Built once: the context is part of urllib3's pool key.
        self._tls_context = create_ssl_context()
        super().__init__(*args, **kwargs)

    def build_connection_pool_key_attributes(self, request, verify,
                                             cert=None):
        host_params, pool_kwargs = \
            super().build_connection_pool_key_attributes(
                request, verify, cert)
        if verify is False:
            # urllib3 builds its own context when verification is off, and
            # our context insists on verifying, so only the minimum
            # version can be passed on.
            pool_kwargs['ssl_minimum_version'] = get_tls_min_version()
        else:
            # A CA path in verify (ca_certs) is still loaded into this
            # context by urllib3.
            pool_kwargs['ssl_context'] = self._tls_context
        return host_params, pool_kwargs


def mount_tls_adapter(session):
    """Make an existing requests session use TLSAdapter for HTTPS."""
    session.mount('https://', TLSAdapter())
    return session


def create_session():
    """Return a new requests session that honours the TLS settings."""
    return mount_tls_adapter(requests.Session())
