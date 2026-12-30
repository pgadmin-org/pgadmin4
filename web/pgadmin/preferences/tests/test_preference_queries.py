##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Check that preferences are registered and read with few queries."""

import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import event

from pgadmin.model import db, Preferences as PrefTable, UserPreference, \
    ModulePreference, PreferenceCategory
from pgadmin.utils.constants import INTERNAL
from pgadmin.utils.preferences import Preferences
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils.user_utils import add_user

MODULE = 'test_preference_queries'


@contextmanager
def recorded_queries():
    """Collect the SQL statements that are run inside the block."""
    statements = []

    def record(_conn, _cursor, statement, *_args):
        statements.append(statement)

    event.listen(db.engine, 'before_cursor_execute', record)
    try:
        yield statements
    finally:
        event.remove(db.engine, 'before_cursor_execute', record)


class PreferenceQueriesTestCase(BaseTestGenerator):
    scenarios = [('Preferences are looked up together', dict())]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def register(self, *names):
        """Register the module as an application start does."""
        Preferences.modules.pop(MODULE, None)
        module = Preferences(MODULE)
        prefs = [module.register('category', 'pref_%d' % i, 'Label',
                                 'integer', i) for i in range(3)]
        return prefs + [module.register('category', name, 'Label', 'select',
                                        None) for name in ('list', *names)]

    def values(self):
        """Return the values of the test module, as the browser gets them."""
        module = next(m for m in Preferences.preferences()
                      if m['name'] == MODULE)
        return [p['value'] for p in module['categories'][0]['preferences']
                if p['name'] != 'pref_new']

    def runTest(self):
        """Register and read the preferences, and count the queries."""
        user = SimpleNamespace(id=1)
        other_user = add_user(self, 'preferences@example.com', INTERNAL)
        with patch('pgadmin.utils.preferences.current_user', user):
            # Each application context reads the ids once.
            with self.app.app_context():
                ids = [p.pid for p in self.register()]
                self.assertEqual(len(set(ids)), 4)
                # A duplicate row must not take over from the first one.
                row = db.session.get(PrefTable, ids[0])
                db.session.add(PrefTable(cid=row.cid, name=row.name))
                db.session.commit()

            with self.app.app_context():
                with recorded_queries() as queries:
                    prefs = self.register()
                self.assertEqual([p.pid for p in prefs], ids)
                self.assertEqual(len(queries), 3, queries)

                # As if another process had added the row after that.
                row = PrefTable(cid=prefs[0].cid, name='pref_new')
                db.session.add(row)
                db.session.commit()
                self.assertEqual(self.register('pref_new')[-1].pid, row.id)
                self.assertEqual(PrefTable.query.filter_by(
                    cid=row.cid, name=row.name).count(), 1)

                prefs[1].set(42)
                prefs[2].set(43, user_id=other_user)
                prefs[3].set(['a', 'b'])
                with recorded_queries() as queries:
                    self.assertEqual(self.values(), [0, 42, 2, ['a', 'b']])
                    # Reading a value must not save it again.
                    db.session.flush()
                self.assertEqual(len(queries), 1, queries)
                self.assertEqual(prefs[1].get(), 42)

    def tearDown(self):
        """Delete the rows of the test module."""
        Preferences.modules.pop(MODULE, None)
        with self.app.app_context():
            module = ModulePreference.query.filter_by(name=MODULE).one()
            category = PreferenceCategory.query.filter_by(mid=module.id).one()
            for pref in PrefTable.query.filter_by(cid=category.id):
                UserPreference.query.filter_by(pid=pref.id).delete()
            # One at a time, in the order that the foreign keys need.
            PrefTable.query.filter_by(cid=category.id).delete()
            PreferenceCategory.query.filter_by(id=category.id).delete()
            ModulePreference.query.filter_by(id=module.id).delete()
            db.session.commit()
