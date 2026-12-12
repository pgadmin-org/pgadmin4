##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Verify that external authentication providers are only loaded in server
mode, and that desktop mode is left with internal authentication alone.
LDAP is further only loaded when it is in AUTHENTICATION_SOURCES.
"""

import sys

import config
from pgadmin.authenticate.registry import AuthSourceRegistry
from pgadmin.utils.route import BaseTestGenerator

# Providers registered as authentication sources. MFA is deliberately absent:
# it is loaded by the same registry but registers no auth source of its own.
EXTERNAL_SOURCES = ['kerberos', 'ldap', 'oauth2', 'webserver']

# Modules whose import can be asserted on. mfa is excluded because
# pgadmin/browser/__init__.py and pgadmin/user_login_check.py both import
# pgadmin.authenticate.mfa.utils unconditionally, so the mfa package is
# present in sys.modules in desktop mode whatever this registry does.
EXTERNAL_MODULES = [
    'pgadmin.authenticate.{0}'.format(name) for name in EXTERNAL_SOURCES
]


class AuthSourceGatingTestCase(BaseTestGenerator):
    """Checks AuthSourceRegistry.load_modules() honours config.SERVER_MODE,
    and config.AUTHENTICATION_SOURCES for LDAP."""

    scenarios = [
        ('desktop mode registers internal authentication only',
         dict(server_mode=False, auth_sources=['internal', 'ldap'],
              expected=[])),
        ('server mode registers every external provider when LDAP is '
         'configured',
         dict(server_mode=True, auth_sources=['internal', 'ldap'],
              expected=EXTERNAL_SOURCES)),
        ('server mode does not load LDAP when it is not configured',
         dict(server_mode=True, auth_sources=['internal'],
              expected=[s for s in EXTERNAL_SOURCES if s != 'ldap'])),
    ]

    # Pure registry-contract test - no Postgres server interaction needed, so
    # skip BaseTestGenerator.setUp's connect_server().
    def setUp(self):
        import pgadmin.authenticate as auth_package

        self._orig_server_mode = config.SERVER_MODE
        self._orig_auth_sources = config.AUTHENTICATION_SOURCES
        self._orig_registry = dict(AuthSourceRegistry._registry or {})
        self._orig_objects = dict(AuthSourceRegistry._objects or {})
        self._orig_modules = {
            module: sys.modules.get(module) for module in EXTERNAL_MODULES}
        self._orig_attrs = {
            source: getattr(auth_package, source, None)
            for source in EXTERNAL_SOURCES}

    def tearDown(self):
        import pgadmin.authenticate as auth_package

        config.SERVER_MODE = self._orig_server_mode
        config.AUTHENTICATION_SOURCES = self._orig_auth_sources
        AuthSourceRegistry._registry = self._orig_registry
        AuthSourceRegistry._objects = self._orig_objects
        # Put the original provider modules back too. The restored registry
        # holds their classes, so leaving the re-imported modules in place
        # would make later tests patch a different class from the one the
        # application instantiates.
        for module, orig in self._orig_modules.items():
            if orig is None:
                sys.modules.pop(module, None)
            else:
                sys.modules[module] = orig
        for source, orig in self._orig_attrs.items():
            if orig is None:
                if hasattr(auth_package, source):
                    delattr(auth_package, source)
            else:
                setattr(auth_package, source, orig)

    def _reset_registry(self):
        """Empty the registry and drop the external provider modules, so that
        load_modules() is observed importing them (or not) from scratch.
        """
        import pgadmin.authenticate as auth_package

        for source, module in zip(EXTERNAL_SOURCES, EXTERNAL_MODULES):
            sys.modules.pop(module, None)
            # Clearing sys.modules alone is not enough. load_modules() reaches
            # these with "from . import <provider>", which finds the attribute
            # already set on the parent package by whichever earlier test
            # imported it, and so returns the previous module object without
            # re-executing it. The provider then never re-registers itself and
            # the registry looks empty for that one alone. Dropping the
            # attribute as well forces the real import.
            if hasattr(auth_package, source):
                delattr(auth_package, source)

        AuthSourceRegistry._registry = dict()
        AuthSourceRegistry._objects = dict()

        internal = sys.modules.get('pgadmin.authenticate.internal')
        if internal is not None and \
                hasattr(internal, 'InternalAuthentication'):
            AuthSourceRegistry._registry['internal'] = \
                internal.InternalAuthentication

    def runTest(self):
        config.SERVER_MODE = self.server_mode
        config.AUTHENTICATION_SOURCES = self.auth_sources
        self._reset_registry()

        AuthSourceRegistry.load_modules(_MockApp() if self.server_mode
                                        else None)

        registered = list(AuthSourceRegistry._registry.keys())
        self.assertIn(
            'internal', registered,
            "Internal authentication must be registered in both modes")

        for source, module in zip(EXTERNAL_SOURCES, EXTERNAL_MODULES):
            if source in self.expected:
                self.assertIn(
                    source, registered,
                    "{0} must be registered".format(source))
                self.assertIn(
                    module, sys.modules,
                    "{0} must be imported".format(module))
            else:
                self.assertNotIn(
                    source, registered,
                    "{0} must not be registered".format(source))
                self.assertNotIn(
                    module, sys.modules,
                    "{0} must not be imported".format(module))


class _MockApp:
    """The minimum Flask-like surface the providers' init_app() touches."""

    class _LoginManager:
        logout_view = None

    class _Logger:
        def warning(self, *args, **kwargs):
            pass

    def __init__(self):
        self.login_manager = self._LoginManager()
        self.logger = self._Logger()

    def register_blueprint(self, *args, **kwargs):
        pass

    def register_logout_hook(self, *args, **kwargs):
        pass
