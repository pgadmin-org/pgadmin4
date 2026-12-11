************
Version 9.21
************

Release date: TBD

This release contains a number of bug fixes and new features since the release of pgAdmin 4 v9.20.

.. warning:: pgAdmin now requires TLS 1.3 for its own outbound HTTPS
    connections (the AI assistant providers, the upgrade check, pgEdge
    Starfleet, OAuth2 login and the Azure and Google cloud deployment
    clients), for LDAP connections using ``ldaps://`` or StartTLS, and for the
    HTTPS listener of the container. LDAP previously used TLS 1.2. Anything
    that only supports TLS 1.2, such as an older LDAP server, a proxy or an
    OAuth2 or AI provider endpoint, will fail to connect after upgrading. To
    allow TLS 1.2 again, set ``TLS_MIN_VERSION = 'TLSv1.2'`` in
    ``config_local.py``, or set ``PGADMIN_CONFIG_TLS_MIN_VERSION="'TLSv1.2'"``
    in the container environment. Connections to PostgreSQL servers are not
    affected; they use the SSL minimum protocol version of each server.

.. warning:: The Windows installer and the executables it installs are now
    signed with a new code signing certificate, and the publisher name
    shown by Windows has changed from
    ``Open Source Developer, David John Page`` to
    ``Open Source Developer David Page``. Windows SmartScreen may warn about
    the installer until the new certificate has built up a reputation. If you allow software by publisher or certificate, for
    example with AppLocker or Windows Defender Application Control, update
    those rules for the new certificate before upgrading.

Supported Database Servers
**************************
**PostgreSQL**: 15, 16, 17, 18 and 19

**EDB Advanced Server**: 15, 16, 17 and 18

Bundled PostgreSQL Utilities
****************************
**psql**, **pg_dump**, **pg_dumpall**, **pg_restore**: 19.0


New features
************


Housekeeping
************


Bug fixes
*********

