##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Exercise the migration that widens user preference values."""

import importlib.util
import io
import os
import unittest

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from pgadmin.utils.route import BaseTestGenerator


def _load_migration():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        *([os.pardir] * 3), 'migrations', 'versions',
                        'widen_user_preferences_value_.py')
    spec = importlib.util.spec_from_file_location(
        'widen_user_preferences_value', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UserPreferenceMigrationTestCase(BaseTestGenerator):
    scenarios = [
        ('SQLite preserves existing and long values', dict(sqlite=True)),
        ('PostgreSQL generates unbounded text column', dict(sqlite=False)),
    ]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        migration = _load_migration()
        if not self.sqlite:
            output = io.StringIO()
            context = MigrationContext.configure(
                dialect_name='postgresql',
                opts={'as_sql': True, 'output_buffer': output})
            with Operations.context(context):
                migration.upgrade()
            self.assertIn(
                'ALTER TABLE user_preferences ALTER COLUMN value TYPE TEXT',
                output.getvalue())
            return

        engine = sa.create_engine('sqlite://')
        try:
            with engine.begin() as conn:
                conn.execute(sa.text(
                    'CREATE TABLE user_preferences ('
                    'pid INTEGER NOT NULL, uid INTEGER NOT NULL, '
                    'value VARCHAR(1024) NOT NULL, PRIMARY KEY (pid, uid))'))
                conn.execute(sa.text(
                    'INSERT INTO user_preferences VALUES (1, 1, :value)'),
                    {'value': 'existing'})
                with Operations.context(MigrationContext.configure(conn)):
                    migration.upgrade()

                columns = sa.inspect(conn).get_columns('user_preferences')
                value = next(c for c in columns if c['name'] == 'value')
                self.assertIsInstance(value['type'], sa.Text)
                self.assertFalse(value['nullable'])
                self.assertEqual(conn.execute(sa.text(
                    'SELECT value FROM user_preferences')).scalar(),
                    'existing')

                long_value = 'x' * 1057
                conn.execute(sa.text(
                    'UPDATE user_preferences SET value = :value'),
                    {'value': long_value})
                self.assertEqual(conn.execute(sa.text(
                    'SELECT value FROM user_preferences')).scalar(),
                    long_value)
        finally:
            engine.dispose()
