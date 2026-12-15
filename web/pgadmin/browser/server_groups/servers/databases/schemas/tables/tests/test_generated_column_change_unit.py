##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Unit tests for BaseTableView._generated_column_change(), which decides
whether Schema Diff changes a generated column's expression in place or
drops and adds the column again (#11054).
"""

from pgadmin.browser.server_groups.servers.databases.schemas.tables.utils \
    import BaseTableView
from pgadmin.utils.route import BaseTestGenerator

STORED = {'colconstype': 'g', 'genexpr': '(a * 2)', 'attgenerated': 's'}


class TestGeneratedColumnChange(BaseTestGenerator):
    """Unit tests for BaseTableView._generated_column_change()."""

    scenarios = [
        ('An expression changes in place on PostgreSQL 17',
         dict(data=dict(STORED, genexpr='(a * 3)'), old_data=STORED,
              version=170000, expected='set_expression')),
        ('An expression change recreates the column before PostgreSQL 17',
         dict(data=dict(STORED, genexpr='(a * 3)'), old_data=STORED,
              version=160000, expected='recreate')),
        ('Switching between stored and virtual recreates the column',
         dict(data=dict(STORED, attgenerated='v'), old_data=STORED,
              version=180000, expected='recreate')),
        ('Switching kind and expression together recreates the column',
         dict(data=dict(STORED, genexpr='(a * 3)', attgenerated='v'),
              old_data=STORED, version=180000, expected='recreate')),
        ('A kind the server does not report is left alone',
         dict(data=dict(STORED, attgenerated='v'),
              old_data={'colconstype': 'g', 'genexpr': '(a * 2)'},
              version=180000, expected=None)),
        ('An unchanged generated column is left alone',
         dict(data=dict(STORED), old_data=STORED, version=180000,
              expected=None)),
        ('A partial update that does not mention the expression is left '
         'alone',
         dict(data={'description': 'changed'}, old_data=STORED,
              version=160000, expected=None)),
        ('A column that is generated on one side only is left alone',
         dict(data={'colconstype': 'n', 'genexpr': None}, old_data=STORED,
              version=180000, expected=None)),
        ('A column that is not generated is left alone',
         dict(data={'colconstype': 'n', 'defval': '1'},
              old_data={'colconstype': 'n', 'defval': '2'},
              version=180000, expected=None)),
    ]

    def runTest(self):
        self.assertEqual(
            BaseTableView._generated_column_change(
                self.data, self.old_data, self.version),
            self.expected)
