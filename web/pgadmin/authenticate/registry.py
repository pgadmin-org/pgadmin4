##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""External Authentication Registry."""


import config
from pgadmin.utils.constants import LDAP
from pgadmin.utils.dynamic_registry import create_registry_metaclass


@classmethod
def load_modules(cls, app=None):
    submodules = []
    from . import internal as module
    submodules.append(module)

    if config.SERVER_MODE:
        from . import kerberos as module
        submodules.append(module)

        # The LDAP source pulls in ldap3, about 40ms of imports, so it is
        # only loaded when it is configured. Sources are only ever looked
        # up from AUTHENTICATION_SOURCES, and looking up one that was never
        # loaded raises rather than skipping it, so login fails closed.
        if LDAP in config.AUTHENTICATION_SOURCES:
            from . import ldap as module
            submodules.append(module)

        from . import mfa as module
        submodules.append(module)

        from . import oauth2 as module
        submodules.append(module)

        from . import webserver as module
        submodules.append(module)

    for module in submodules:
        if "init_app" in module.__dict__.keys():
            module.__dict__["init_app"](app)


AuthSourceRegistry = create_registry_metaclass(
    "AuthSourceRegistry", __package__, load_modules=load_modules,
    decorate_as_module=True
)
