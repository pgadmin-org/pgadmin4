##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Exercise the migration that removes the old default Escape from the
saved Import/Export settings."""

import importlib.util
import json
import os
import unittest

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from pgadmin.utils.route import BaseTestGenerator


def _load_migration():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        *([os.pardir] * 3), 'migrations', 'versions',
                        'reset_import_export_escape_.py')
    spec = importlib.util.spec_from_file_location(
        'reset_import_export_escape', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ImportExportEscapeMigrationTestCase(BaseTestGenerator):
    scenarios = [
        ('The old default Escape is removed', dict(
            saved=json.dumps({'format': 'csv', 'quote': '"', 'escape': "'"}),
            expected=json.dumps({'format': 'csv', 'quote': '"'}))),
        ('Another Escape is kept', dict(
            saved=json.dumps({'quote': '"', 'escape': '\\'}),
            expected=None)),
        ('The Escape of another Quote is kept', dict(
            saved=json.dumps({'quote': "'", 'escape': "'"}),
            expected=None)),
        ('Settings without Escape are kept', dict(
            saved=json.dumps({'format': 'binary'}), expected=None)),
        ('A null setting is kept', dict(saved='null', expected=None)),
        ('An invalid setting is kept', dict(saved='{', expected=None)),
    ]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        engine = sa.create_engine('sqlite://')
        try:
            with engine.begin() as conn:
                conn.execute(sa.text(
                    'CREATE TABLE setting ('
                    'user_id INTEGER NOT NULL, setting VARCHAR(256) NOT NULL,'
                    ' value TEXT, PRIMARY KEY (user_id, setting))'))
                insert = sa.text('INSERT INTO setting VALUES (:u, :s, :v)')
                other = json.dumps({'quote': '"', 'escape': "'"})
                conn.execute(insert, [
                    {'u': 1, 's': 'import_export_setting', 'v': self.saved},
                    {'u': 1, 's': 'another_setting', 'v': other},
                    {'u': 2, 's': 'import_export_setting', 'v': None}])

                with Operations.context(MigrationContext.configure(conn)):
                    _load_migration().upgrade()

                self.assertEqual(
                    [tuple(row) for row in conn.execute(sa.text(
                        'SELECT value FROM setting '
                        'ORDER BY user_id, setting'))],
                    [(other,), (self.expected or self.saved,), (None,)])
        finally:
            engine.dispose()
