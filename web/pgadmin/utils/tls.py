##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Certificate verification for pgAdmin's own outbound HTTPS requests."""

import logging
import os
import ssl

import config

# Deliberately only the standard library and config are imported here, so
# that this module can be loaded from a Gunicorn config file without
# importing the Flask app.
_logger = logging.getLogger(__name__)

_TLS_VERSIONS = {
    'TLSv1.2': ssl.TLSVersion.TLSv1_2,
    'TLSv1.3': ssl.TLSVersion.TLSv1_3,
}
_DEFAULT_TLS_VERSION = 'TLSv1.3'

_version_warned = False
_groups_warned = False
_groups_error_logged = False


def get_ca_file():
    """
    Return the CA bundle that outbound HTTPS requests should verify against.

    config.CA_FILE wins if the file exists; the macOS app ships one and the
    container points it at the system bundle. Otherwise use certifi's
    bundle, because the Python in the macOS app has no usable default CA
    store. Setting CA_FILE to None or '' selects Python's own defaults (the
    system store on most platforms). Returns None when Python's defaults
    should be used.
    """
    ca_file = getattr(config, 'CA_FILE', None)
    if not ca_file:
        return None
    if os.path.isfile(ca_file):
        return ca_file
    try:
        import certifi
        return certifi.where()
    except ImportError:
        return None


def get_tls_min_version():
    """
    Return config.TLS_MIN_VERSION as an ssl.TLSVersion.

    Only 'TLSv1.2' and 'TLSv1.3' are accepted; anything else logs a warning
    and falls back to TLSv1.3 (the warning is logged once per process).
    """
    global _version_warned

    value = getattr(config, 'TLS_MIN_VERSION', _DEFAULT_TLS_VERSION)
    version = _TLS_VERSIONS.get(value) if isinstance(value, str) else None
    if version is None:
        if not _version_warned:
            _version_warned = True
            _logger.warning(
                "Invalid TLS_MIN_VERSION %r; it must be 'TLSv1.2' or "
                "'TLSv1.3'. Using %s.", value, _DEFAULT_TLS_VERSION)
        version = _TLS_VERSIONS[_DEFAULT_TLS_VERSION]
    return version


def apply_tls_settings(context):
    """
    Apply config.TLS_MIN_VERSION and config.TLS_GROUPS to an ssl.SSLContext.

    The groups are only applied where SSLContext.set_groups exists (Python
    3.15 and later); on older versions a single warning is logged if
    TLS_GROUPS is set. If OpenSSL rejects TLS_GROUPS, a single error is
    logged and the context keeps its default groups. Returns the context so
    that calls can be chained.
    """
    global _groups_warned, _groups_error_logged

    context.minimum_version = get_tls_min_version()

    groups = getattr(config, 'TLS_GROUPS', None)
    if groups:
        set_groups = getattr(context, 'set_groups', None)
        if set_groups is not None:
            try:
                set_groups(groups)
            except (ssl.SSLError, ValueError) as e:
                if not _groups_error_logged:
                    _groups_error_logged = True
                    _logger.error(
                        "Invalid TLS_GROUPS %r (%s); using the default "
                        "groups of OpenSSL instead.", groups, e)
        elif not _groups_warned:
            _groups_warned = True
            _logger.warning(
                "TLS_GROUPS is set but this Python does not support "
                "ssl.SSLContext.set_groups (Python 3.15 or later is "
                "needed); it is being ignored.")
    return context


def create_ssl_context():
    """
    Return a verifying client SSL context that uses get_ca_file() and the
    TLS_MIN_VERSION and TLS_GROUPS settings.
    """
    context = ssl.create_default_context(cafile=get_ca_file())
    return apply_tls_settings(context)


def ca_file_env():
    """
    Return the environment that makes a child process verify against
    get_ca_file(), for Python code (such as pgacloud) that relies on
    OpenSSL's default verify paths.
    """
    ca_file = get_ca_file()
    return {'SSL_CERT_FILE': ca_file} if ca_file else {}
