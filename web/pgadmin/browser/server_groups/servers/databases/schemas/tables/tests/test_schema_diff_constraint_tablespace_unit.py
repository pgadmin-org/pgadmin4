##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Unit tests for Schema Diff ignoring the tablespace of constraints.

When a constraint differs in something else as well, it is compared and
updated by table_constraint_comp(). With the "ignore tablespace" option the
tablespace must not count as a difference, and must not be passed on to the
update, or the script would move the index anyway. A constraint that has to
be dropped and added again must be added in the target's tablespace.
"""

import copy

from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    schema_diff_table_utils import SchemaDiffTableCompare
from pgadmin.utils.route import BaseTestGenerator


def _constraint(**overrides):
    """A primary key, unique or exclusion constraint as returned by its
    properties query."""
    constraint = dict(
        oid=16450, name='orders_key', col_count=1, condeferrable=False,
        condeferred=False, columns=[{'column': 'id'}], comment=None,
        spcname='pga_ts', fillfactor=None,
    )
    constraint.update(overrides)
    return constraint


class TestSchemaDiffConstraintTablespaceUnit(BaseTestGenerator):
    """Unit tests for SchemaDiffTableCompare.table_constraint_comp()."""

    scenarios = [
        ('A primary key that only differs in its tablespace is unchanged '
         'when tablespaces are ignored',
         dict(constraint_type='primary_key', ignore_tablespace=True,
              source=dict(spcname='pga_ts'),
              target=dict(spcname='pga_ts2'),
              changed=False)),
        ('A primary key that also differs in its comment keeps its '
         'tablespace when tablespaces are ignored',
         dict(constraint_type='primary_key', ignore_tablespace=True,
              source=dict(spcname='pga_ts', comment='new'),
              target=dict(spcname='pga_ts2'),
              changed=True)),
        ('A unique constraint of a partitioned table in the default '
         'tablespace keeps the target tablespace when tablespaces are '
         'ignored',
         dict(constraint_type='unique_constraint', ignore_tablespace=True,
              source=dict(spcname=None, comment='new'),
              target=dict(spcname='pga_ts2'),
              changed=True)),
        ('An exclusion constraint that also differs in its comment keeps '
         'its tablespace when tablespaces are ignored',
         dict(constraint_type='exclude_constraint', ignore_tablespace=True,
              source=dict(spcname='pga_ts', comment='new'),
              target=dict(spcname='pga_ts2'),
              changed=True)),
        ('A primary key moves to the source tablespace when tablespaces '
         'are compared',
         dict(constraint_type='primary_key', ignore_tablespace=False,
              source=dict(spcname='pga_ts', comment='new'),
              target=dict(spcname='pga_ts2'),
              changed=True)),
        ('A recreated primary key keeps the target tablespace when '
         'tablespaces are ignored',
         dict(constraint_type='primary_key', ignore_tablespace=True,
              source=dict(spcname='pga_ts', condeferrable=True),
              target=dict(spcname='pga_ts2'),
              recreated='pga_ts2')),
        ('A recreated unique constraint of a partitioned table in the '
         'default tablespace stays there when tablespaces are ignored',
         dict(constraint_type='unique_constraint', ignore_tablespace=True,
              source=dict(spcname='pga_ts2', col_count=2,
                          columns=[{'column': 'id'}, {'column': 'b'}]),
              target=dict(spcname=None),
              recreated=None)),
        ('A recreated exclusion constraint keeps the target tablespace '
         'when tablespaces are ignored',
         dict(constraint_type='exclude_constraint', ignore_tablespace=True,
              source=dict(spcname='pga_ts',
                          columns=[{'column': 'id'}, {'column': 'b'}]),
              target=dict(spcname='pga_ts2'),
              recreated='pga_ts2')),
        ('A recreated primary key moves to the source tablespace when '
         'tablespaces are compared',
         dict(constraint_type='primary_key', ignore_tablespace=False,
              source=dict(spcname='pga_ts', condeferrable=True),
              target=dict(spcname='pga_ts2'),
              recreated='pga_ts')),
    ]

    def runTest(self):
        source = {self.constraint_type: [
            _constraint(oid=16450, **self.source)]}
        target = {self.constraint_type: [
            _constraint(oid=17450, **self.target)]}

        diff = SchemaDiffTableCompare.table_constraint_comp(
            copy.deepcopy(source), copy.deepcopy(target),
            ignore_tablespace=self.ignore_tablespace)[self.constraint_type]

        if hasattr(self, 'recreated'):
            self.assertEqual(diff['changed'], [])
            self.assertEqual([c['name'] for c in diff['deleted']],
                             ['orders_key'])
            self.assertEqual([c['name'] for c in diff['added']],
                             ['orders_key'])
            self.assertEqual(diff['added'][0]['spcname'], self.recreated)
            return

        self.assertEqual(diff['added'], [])
        self.assertEqual(diff['deleted'], [])
        if not self.changed:
            self.assertEqual(diff['changed'], [])
            return

        self.assertEqual([c['name'] for c in diff['changed']],
                         ['orders_key'])
        changed = diff['changed'][0]
        if self.ignore_tablespace:
            self.assertNotIn('spcname', changed)
        else:
            self.assertEqual(changed['spcname'], self.source['spcname'])
