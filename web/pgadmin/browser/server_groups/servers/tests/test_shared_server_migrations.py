##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The migrations that remove the owner's secrets from shared server user
records must remove only a copy that equals the owner's current value, and
nothing else.

They run on a throwaway in-memory database that has just the two tables
they read, so no server or pgAdmin database is needed."""

import importlib.util
import json
import os
import unittest

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from pgadmin.utils.route import BaseTestGenerator

_VERSIONS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    *([os.pardir] * 5), 'migrations', 'versions')

OWNER_SSL = 'owner-ssl-passphrase-example'
OWNER_OAUTH = 'owner-oauth-secret-example'
OWNER_PASSWORD = 'owner-param-password-example'
OWN_VALUE = 'users-own-value-example'


def _load(filename):
    spec = importlib.util.spec_from_file_location(
        filename[:-3].rstrip('_'), os.path.join(_VERSIONS, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_upgrade(module, owner_params, user_params, create_tables=True,
                 json_as_text=False):
    """Run the upgrade on one owner and one user record, and return the
    user's connection_params afterwards.

    With json_as_text the JSON columns are read back as strings, which is
    what a PostgreSQL configuration database gives inside pgAdmin (it
    registers a text loader for the json type). A migration that only
    accepts a dict then skips every row without any error."""
    engine = sa.create_engine(
        'sqlite://',
        **(dict(json_deserializer=lambda value: value)
           if json_as_text else {}))
    with engine.begin() as conn:
        if create_tables:
            conn.execute(sa.text(
                'CREATE TABLE server (id INTEGER PRIMARY KEY, '
                'connection_params JSON)'))
            conn.execute(sa.text(
                'CREATE TABLE sharedserver (id INTEGER PRIMARY KEY, '
                'osid INTEGER, connection_params JSON)'))
            server = sa.table('server', sa.column('id'),
                              sa.column('connection_params', sa.JSON))
            shared = sa.table('sharedserver', sa.column('id'),
                              sa.column('osid'),
                              sa.column('connection_params', sa.JSON))
            conn.execute(server.insert().values(
                id=1, connection_params=owner_params))
            conn.execute(shared.insert().values(
                id=1, osid=1, connection_params=user_params))

        with Operations.context(MigrationContext.configure(conn)):
            module.upgrade()
            # A second run must change nothing more.
            module.upgrade()

        if not create_tables:
            return None
        return conn.execute(sa.text(
            'SELECT connection_params FROM sharedserver WHERE id = 1'
        )).scalar()


_CASES = [
    ('sslpassword: the copy of the owner\'s value is removed',
     dict(file='sharedserver_drop_sslpassword_.py',
          owner={'sslpassword': OWNER_SSL, 'sslmode': 'require'},
          user={'sslpassword': OWNER_SSL, 'sslmode': 'disable'},
          expected={'sslmode': 'disable'})),
    ('sslpassword: the user\'s own value is kept',
     dict(file='sharedserver_drop_sslpassword_.py',
          owner={'sslpassword': OWNER_SSL},
          user={'sslpassword': OWN_VALUE},
          expected={'sslpassword': OWN_VALUE})),
    ('sslpassword: a copy of a value the owner has since changed is '
     'kept',
     dict(file='sharedserver_drop_sslpassword_.py',
          owner={'sslpassword': 'owner-new-value-example'},
          user={'sslpassword': OWNER_SSL},
          expected={'sslpassword': OWNER_SSL})),
    ('sslpassword: a copy of a value the owner has since removed is '
     'kept',
     dict(file='sharedserver_drop_sslpassword_.py',
          owner={'sslmode': 'require'},
          user={'sslpassword': OWNER_SSL},
          expected={'sslpassword': OWNER_SSL})),
    ('secrets: copies of the owner\'s values are removed',
     dict(file='sharedserver_drop_owner_secrets_.py',
          owner={'oauth_client_secret': OWNER_OAUTH,
                 'password': OWNER_PASSWORD, 'sslmode': 'require'},
          user={'oauth_client_secret': OWNER_OAUTH,
                'password': OWNER_PASSWORD, 'sslmode': 'disable'},
          expected={'sslmode': 'disable'})),
    ('secrets: the user\'s own values are kept',
     dict(file='sharedserver_drop_owner_secrets_.py',
          owner={'oauth_client_secret': OWNER_OAUTH,
                 'password': OWNER_PASSWORD},
          user={'oauth_client_secret': OWN_VALUE,
                'password': OWN_VALUE},
          expected={'oauth_client_secret': OWN_VALUE,
                    'password': OWN_VALUE})),
    ('secrets: only the key that equals the owner\'s is removed',
     dict(file='sharedserver_drop_owner_secrets_.py',
          owner={'oauth_client_secret': OWNER_OAUTH,
                 'password': OWNER_PASSWORD},
          user={'oauth_client_secret': OWNER_OAUTH,
                'password': OWN_VALUE},
          expected={'password': OWN_VALUE})),
    ('secrets: a copy of a value the owner has since changed is kept',
     dict(file='sharedserver_drop_owner_secrets_.py',
          owner={'oauth_client_secret': 'owner-new-value-example'},
          user={'oauth_client_secret': OWNER_OAUTH},
          expected={'oauth_client_secret': OWNER_OAUTH})),
    ('secrets: a copy of a value the owner has since removed is kept',
     dict(file='sharedserver_drop_owner_secrets_.py',
          owner={'sslmode': 'require'},
          user={'password': OWNER_PASSWORD},
          expected={'password': OWNER_PASSWORD})),
    ('secrets: records with no connection parameters are left alone',
     dict(file='sharedserver_drop_owner_secrets_.py',
          owner={'password': OWNER_PASSWORD},
          user=None, expected=None)),
]


class SharedServerMigrationsTestCase(BaseTestGenerator):
    """Each migration removes the owner's copy and keeps the rest, whether
    the JSON columns are read back as objects or as text."""

    scenarios = [
        (name + (' (JSON read as text)' if as_text else ''),
         dict(params, json_as_text=as_text))
        for as_text in (False, True)
        for name, params in _CASES
    ]

    def setUp(self):
        # No server needed: skip BaseTestGenerator's setup.
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        result = _run_upgrade(_load(self.file), self.owner, self.user,
                              json_as_text=self.json_as_text)
        if isinstance(result, str):
            result = json.loads(result)
        self.assertEqual(result, self.expected)


class SharedServerMigrationsNoTablesTestCase(BaseTestGenerator):
    """On a database that has no such tables yet, the migrations do
    nothing instead of failing."""

    scenarios = [
        ('sslpassword', dict(file='sharedserver_drop_sslpassword_.py')),
        ('secrets', dict(file='sharedserver_drop_owner_secrets_.py')),
    ]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        _run_upgrade(_load(self.file), {}, {}, create_tables=False)
