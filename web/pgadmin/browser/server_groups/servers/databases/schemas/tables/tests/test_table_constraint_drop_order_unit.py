##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Unit tests for constraint drop ordering in BaseTableView.get_sql() and
recreated constraint deleted entries in SchemaDiffTableCompare.

PostgreSQL rejects ALTER COLUMN ... DROP NOT NULL while the column belongs
to a primary key (`ERROR: column "..." is in a primary key`), so any
removed or recreated constraints must be dropped before column changes
are emitted, while added/changed constraints remain after column changes.
"""

from contextlib import ExitStack
import copy
from unittest.mock import MagicMock, patch

from pgadmin.browser.server_groups.servers.databases.schemas.tables import (
    utils as tables_utils,
)
from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    columns import utils as column_utils
from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    constraints.check_constraint import utils as check_utils
from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    constraints.exclusion_constraint import utils as exclusion_utils
from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    constraints.foreign_key import utils as fkey_utils
from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    constraints.index_constraint import utils as idxcons_utils
from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    schema_diff_table_utils import SchemaDiffTableCompare
from pgadmin.utils.route import BaseTestGenerator


def _col(name, attnum=1, attnotnull=True, cltype='character varying',
         attlen=36):
    return dict(
        name=name,
        attnum=attnum,
        cltype=cltype,
        typname=cltype,
        typnspname='pg_catalog',
        isdup=False,
        attndims=0,
        atttypmod=attlen + 4 if attlen else -1,
        elemoid=1043,
        displaytypname='{0}({1})'.format(cltype, attlen) if attlen else cltype,
        attlen=attlen,
        attprecision=None,
        attnotnull=attnotnull,
        defval=None,
        attidentity='',
        colconstype='n',
        attstattarget=-1,
        attstorage='x',
        defaultstorage='x',
        collspcname='pg_catalog."default"',
        attoptions=[],
        attacl=[],
        seclabels=[],
        seqincrement=None,
        seqstart=None,
        seqmin=None,
        seqmax=None,
        seqcache=None,
        seqcycle=None,
        seqlastvalue=None,
        seqiscalled=None,
    )


def _pk(name, cols, oid=16400):
    return dict(
        oid=oid,
        name=name,
        col_count=len(cols),
        condeferrable=False,
        condeferred=False,
        columns=[{'column': col} for col in cols],
        include=[],
        comment=None,
        spcname='pg_default',
        fillfactor=None,
    )


def _fk(name, local_cols, ref_cols, oid=16420, table='plan'):
    return dict(
        oid=oid,
        name=name,
        condeferrable=False,
        condeferred=False,
        confupdtype='a',
        confdeltype='a',
        confdelsetcols=None,
        confmatchtype=False,
        convalidated=True,
        conislocal=True,
        fknsp='public',
        fktab=table,
        refnsp='public',
        reftab=table,
        remote_schema='public',
        remote_table=table,
        columns=[
            {'local_column': lc, 'referenced': rc}
            for lc, rc in zip(local_cols, ref_cols)
        ],
    )


def _make_render(old_col_map):
    def fake_render(template, **kwargs):
        if template.endswith('tables/sql/#170000#/update.sql'):
            return ''
        if template.endswith('columns/sql/#170000#/properties.sql'):
            return 'col_props:{0}'.format(kwargs.get('clid'))
        if template.endswith('columns/sql/#170000#/delete.sql'):
            c = kwargs['data']
            return 'ALTER TABLE IF EXISTS {0}.{1} DROP COLUMN IF EXISTS {2};'\
                .format(c['schema'], c['table'], c['name'])
        if template.endswith('columns/sql/#170000#/update.sql'):
            c = kwargs['data']
            o = kwargs['o_data']
            if 'attnotnull' in c and c['attnotnull'] != o['attnotnull']:
                action = 'SET' if c['attnotnull'] else 'DROP'
                return (
                    'ALTER TABLE IF EXISTS {0}.{1}\n'
                    '    ALTER COLUMN {2} {3} NOT NULL;'
                ).format(c['schema'], c['table'], c['name'], action)
            return ''
        if template.endswith('columns/sql/#170000#/create.sql'):
            c = kwargs['data']
            not_null = ' NOT NULL' if c.get('attnotnull') else ''
            return (
                'ALTER TABLE IF EXISTS {0}.{1}\n'
                '    ADD COLUMN {2} {3}{4};'
            ).format(
                c['schema'], c['table'], c['name'], c['cltype'], not_null
            )
        if template.endswith('delete.sql'):
            c = kwargs['data']
            schema = c.get('nspname') or c.get('schema')
            table = c.get('relname') or c.get('table')
            return (
                'ALTER TABLE IF EXISTS {0}.{1} DROP CONSTRAINT IF EXISTS {2};'
            ).format(schema, table, c['name'])
        if template.endswith('index_constraint/sql/#170000#/create.sql'):
            c = kwargs['data']
            cols = ', '.join(col['column'] for col in c['columns'])
            return (
                'ALTER TABLE IF EXISTS {0}.{1}\n'
                '    ADD CONSTRAINT {2} {3} ({4});'
            ).format(
                c['schema'], c['table'], c['name'],
                kwargs['constraint_name'], cols
            )
        if template.endswith('foreign_key/sql/#170000#/create.sql'):
            c = kwargs['data']
            cols = ', '.join(col['local_column'] for col in c['columns'])
            return (
                'ALTER TABLE IF EXISTS {0}.{1}\n'
                '    ADD CONSTRAINT {2} FOREIGN KEY ({3});'
            ).format(c['schema'], c['table'], c['name'], cols)
        return ''

    def fake_execute_dict(sql):
        if sql.startswith('col_props:'):
            attnum = int(sql.split(':', 1)[1])
            return True, {'rows': [copy.deepcopy(old_col_map[attnum])]}
        return True, {'rows': []}

    return fake_render, fake_execute_dict


def _run_table_get_sql(diff_data, old_table, old_cols):
    view = tables_utils.BaseTableView.__new__(tables_utils.BaseTableView)
    view.table_template_path = 'tables/sql/#170000#'
    view.column_template_path = 'columns/sql/#170000#'
    view.blueprint = MagicMock(show_system_objects=False)
    view.acl = ['a', 'r', 'w', 'd', 'D', 'x', 't', 'm']
    view._formatter = lambda did, scid, tid, data: data

    old_col_map = {c['attnum']: c for c in old_cols}
    fake_render, fake_execute_dict = _make_render(old_col_map)
    view.conn = MagicMock()
    view.conn.manager.version = 170000
    view.conn.execute_dict.side_effect = fake_execute_dict
    view.manager = view.conn.manager

    with ExitStack() as stack:
        for mod in (tables_utils, idxcons_utils, fkey_utils, check_utils,
                    exclusion_utils):
            stack.enter_context(
                patch.object(mod, 'render_template', side_effect=fake_render)
            )
        stack.enter_context(
            patch.object(column_utils, 'add_identity_sequence_state')
        )
        sql, _ = view.get_sql(
            1, 2, 3, copy.deepcopy(diff_data),
            {'rows': [copy.deepcopy(old_table)]}
        )
    return sql


class TestTableConstraintDropOrderUnit(BaseTestGenerator):
    """Unit tests verifying DROP CONSTRAINT precedes column alterations."""

    scenarios = [
        ('Recreated PK drops old PK before ALTER COLUMN DROP NOT NULL',
         dict(test_method='test_recreated_pk_drops_before_col_alter')),
        ('Deleted PK drops before ALTER COLUMN DROP NOT NULL',
         dict(test_method='test_deleted_pk_drops_before_col_alter')),
        ('Unique, check, and exclusion drops precede column alter',
         dict(test_method='test_other_constraints_drop_before_col_alter')),
        ('Self-referencing FK drops before PK and column alter',
         dict(test_method='test_fk_drops_before_pk_and_col_alter')),
        ('Reverse PK migration with dropped PK column omits DROP CONSTRAINT',
         dict(test_method='test_reverse_direction_end_to_end')),
        ('Deleting unique and check constraints keeps single-newline format',
         dict(test_method='test_delete_constraints_only_formatting')),
        ('Adding PK after SET NOT NULL keeps single-newline format',
         dict(test_method='test_add_pk_after_set_not_null_formatting')),
    ]

    def runTest(self):
        getattr(self, self.test_method)()

    def test_recreated_pk_drops_before_col_alter(self):
        source_table = {
            'name': 'plan',
            'schema': 'public',
            'columns': [
                _col('plan_id_number', attnum=1, attnotnull=True),
                _col('plan_id', attnum=2, attnotnull=False),
            ],
            'primary_key': [_pk('plan_pk', ['plan_id_number'], oid=16500)],
        }
        target_table = {
            'name': 'plan',
            'schema': 'public',
            'columns': [
                _col('plan_id', attnum=1, attnotnull=True),
            ],
            'primary_key': [_pk('plan_pk', ['plan_id'], oid=16400)],
        }
        diff_data = {}
        diff_data.update(
            SchemaDiffTableCompare.table_col_comp(
                copy.deepcopy(source_table), copy.deepcopy(target_table)
            )
        )
        diff_data.update(
            SchemaDiffTableCompare.table_constraint_comp(
                copy.deepcopy(source_table), copy.deepcopy(target_table)
            )
        )

        sql = _run_table_get_sql(
            diff_data, target_table, target_table['columns']
        )

        drop_stmt = 'DROP CONSTRAINT IF EXISTS plan_pk;'
        alter_stmt = 'ALTER COLUMN plan_id DROP NOT NULL;'
        add_col_stmt = 'ADD COLUMN plan_id_number'
        add_pk_stmt = 'ADD CONSTRAINT plan_pk PRIMARY KEY (plan_id_number);'

        for stmt in (drop_stmt, alter_stmt, add_col_stmt, add_pk_stmt):
            self.assertIn(stmt, sql)
        self.assertEqual(sql.count('DROP CONSTRAINT IF EXISTS plan_pk'), 1)
        self.assertLess(sql.index(drop_stmt), sql.index(alter_stmt))
        self.assertLess(sql.index(alter_stmt), sql.index(add_col_stmt))
        self.assertLess(sql.index(add_col_stmt), sql.index(add_pk_stmt))

    def test_deleted_pk_drops_before_col_alter(self):
        old_col = _col('plan_id', attnum=1, attnotnull=True)
        diff_data = {
            'columns': {
                'changed': [_col('plan_id', attnum=1, attnotnull=False)],
            },
            'primary_key': {
                'deleted': [_pk('plan_pk', ['plan_id'])],
            },
        }
        sql = _run_table_get_sql(
            diff_data, {'name': 'plan', 'schema': 'public'}, [old_col]
        )

        drop_stmt = 'DROP CONSTRAINT IF EXISTS plan_pk;'
        alter_stmt = 'ALTER COLUMN plan_id DROP NOT NULL;'
        self.assertIn(drop_stmt, sql)
        self.assertIn(alter_stmt, sql)
        self.assertEqual(sql.count(drop_stmt), 1)
        self.assertLess(sql.index(drop_stmt), sql.index(alter_stmt))

    def test_other_constraints_drop_before_col_alter(self):
        old_col = _col('code', attnum=1, attnotnull=True)
        diff_data = {
            'columns': {
                'changed': [_col('code', attnum=1, attnotnull=False)],
            },
            'unique_constraint': {
                'deleted': [_pk('tbl_code_key', ['code'])],
            },
            'check_constraint': {
                'deleted': [{'name': 'tbl_code_chk', 'relname': 'tbl'}],
            },
            'exclude_constraint': {
                'deleted': [{'name': 'tbl_code_excl'}],
            },
        }
        sql = _run_table_get_sql(
            diff_data, {'name': 'tbl', 'schema': 'public'}, [old_col]
        )

        alter_pos = sql.index('ALTER COLUMN code DROP NOT NULL;')
        for cname in ('tbl_code_key', 'tbl_code_chk', 'tbl_code_excl'):
            drop_stmt = 'DROP CONSTRAINT IF EXISTS {0};'.format(cname)
            self.assertEqual(sql.count(drop_stmt), 1)
            self.assertLess(sql.index(drop_stmt), alter_pos)

    def test_fk_drops_before_pk_and_col_alter(self):
        old_cols = [
            _col('id', attnum=1, attnotnull=True),
            _col('parent_id', attnum=2, attnotnull=False),
        ]
        diff_data = {
            'columns': {
                'changed': [_col('id', attnum=1, attnotnull=False)],
            },
            'foreign_key': {
                'deleted': [_fk('tbl_parent_fk', ['parent_id'], ['id'])],
                'added': [_fk('tbl_parent_fk', ['parent_id'], ['new_id'])],
            },
            'primary_key': {
                'deleted': [_pk('tbl_pk', ['id'])],
                'added': [_pk('tbl_pk', ['new_id'])],
            },
        }
        sql = _run_table_get_sql(
            diff_data, {'name': 'tbl', 'schema': 'public'}, old_cols
        )

        drop_fk = 'DROP CONSTRAINT IF EXISTS tbl_parent_fk;'
        drop_pk = 'DROP CONSTRAINT IF EXISTS tbl_pk;'
        alter_col = 'ALTER COLUMN id DROP NOT NULL;'
        add_pk = 'ADD CONSTRAINT tbl_pk PRIMARY KEY (new_id);'
        add_fk = 'ADD CONSTRAINT tbl_parent_fk FOREIGN KEY (parent_id);'

        self.assertLess(sql.index(drop_fk), sql.index(drop_pk))
        self.assertLess(sql.index(drop_pk), sql.index(alter_col))
        self.assertLess(sql.index(alter_col), sql.index(add_pk))
        self.assertLess(sql.index(add_pk), sql.index(add_fk))

    def test_reverse_direction_end_to_end(self):
        source_table = {
            'name': 'plan',
            'schema': 'public',
            'columns': [
                _col('plan_id', attnum=1, attnotnull=True),
            ],
            'primary_key': [_pk('plan_pk', ['plan_id'], oid=16500)],
        }
        target_table = {
            'name': 'plan',
            'schema': 'public',
            'columns': [
                _col('plan_id_number', attnum=1, attnotnull=True),
                _col('plan_id', attnum=2, attnotnull=False),
            ],
            'primary_key': [_pk('plan_pk', ['plan_id_number'], oid=16400)],
        }
        diff_data = {}
        diff_data.update(
            SchemaDiffTableCompare.table_col_comp(
                copy.deepcopy(source_table), copy.deepcopy(target_table)
            )
        )
        diff_data.update(
            SchemaDiffTableCompare.table_constraint_comp(
                copy.deepcopy(source_table), copy.deepcopy(target_table)
            )
        )

        sql = _run_table_get_sql(
            diff_data, target_table, target_table['columns']
        )

        drop_col = 'DROP COLUMN IF EXISTS plan_id_number;'
        alter_col = 'ALTER COLUMN plan_id SET NOT NULL;'
        add_pk = 'ADD CONSTRAINT plan_pk PRIMARY KEY (plan_id);'
        self.assertNotIn('DROP CONSTRAINT', sql)
        self.assertLess(sql.index(drop_col), sql.index(alter_col))
        self.assertLess(sql.index(alter_col), sql.index(add_pk))

    def test_delete_constraints_only_formatting(self):
        diff_data = {
            'check_constraint': {
                'deleted': [{'name': 'chk_const', 'relname': 'tbl'}],
            },
            'unique_constraint': {
                'deleted': [_pk('unique', ['col1'])],
            },
        }
        sql = _run_table_get_sql(
            diff_data, {'name': 'tbl', 'schema': 'public'}, []
        )
        self.assertEqual(
            sql,
            'ALTER TABLE IF EXISTS public.tbl DROP CONSTRAINT IF EXISTS '
            'unique;\n'
            'ALTER TABLE IF EXISTS public.tbl DROP CONSTRAINT IF EXISTS '
            'chk_const;',
        )

    def test_add_pk_after_set_not_null_formatting(self):
        old_col = _col('col1', attnum=1, attnotnull=False)
        diff_data = {
            'columns': {
                'changed': [_col('col1', attnum=1, attnotnull=True)],
            },
            'primary_key': {
                'added': [_pk('tbl_pk', ['col1'])],
            },
        }
        sql = _run_table_get_sql(
            diff_data, {'name': 'tbl', 'schema': 'public'}, [old_col]
        )
        self.assertEqual(
            sql,
            'ALTER TABLE IF EXISTS public.tbl\n'
            '    ALTER COLUMN col1 SET NOT NULL;\n'
            'ALTER TABLE IF EXISTS public.tbl\n'
            '    ADD CONSTRAINT tbl_pk PRIMARY KEY (col1);',
        )


class TestSchemaDiffRecreatedConstraintDeletedEntryUnit(BaseTestGenerator):
    """Unit tests verifying table_constraint_comp() puts the target
    constraint definition into deleted when recreating a constraint."""

    scenarios = [
        ('Recreated primary key records target columns in deleted',
         dict(
             constraint_type='primary_key',
             source_constraint=dict(
                 oid=16500, name='plan_pk', col_count=1,
                 condeferrable=False, condeferred=False,
                 columns=[{'column': 'plan_id_number'}],
             ),
             target_constraint=dict(
                 oid=16400, name='plan_pk', col_count=1,
                 condeferrable=False, condeferred=False,
                 columns=[{'column': 'plan_id'}],
             ),
             expected_deleted_cols=[{'column': 'plan_id'}],
             expected_added_cols=[{'column': 'plan_id_number'}],
         )),
        ('Recreated unique constraint records target columns and include in '
         'deleted',
         dict(
             constraint_type='unique_constraint',
             source_constraint=dict(
                 oid=16501, name='tbl_uk', col_count=1,
                 condeferrable=False, condeferred=False,
                 indnullsnotdistinct=False,
                 columns=[{'column': 'new_col'}],
                 include=['inc_new'],
             ),
             target_constraint=dict(
                 oid=16401, name='tbl_uk', col_count=1,
                 condeferrable=False, condeferred=False,
                 indnullsnotdistinct=False,
                 columns=[{'column': 'old_col'}],
                 include=['inc_old'],
             ),
             expected_deleted_cols=[{'column': 'old_col'}],
             expected_added_cols=[{'column': 'new_col'}],
             expected_deleted_include=['inc_old'],
         )),
        ('Recreated foreign key records target columns in deleted',
         dict(
             constraint_type='foreign_key',
             source_constraint=_fk('tbl_fk', ['new_col'], ['id'], oid=16502),
             target_constraint=_fk('tbl_fk', ['old_col'], ['id'], oid=16402),
             expected_deleted_cols=[
                 {'local_column': 'old_col', 'referenced': 'id'},
             ],
             expected_added_cols=[
                 {'local_column': 'new_col', 'referenced': 'id'},
             ],
         )),
    ]

    def runTest(self):
        source = {
            'schema': 'public',
            self.constraint_type: [copy.deepcopy(self.source_constraint)],
        }
        target = {
            'schema': 'public',
            self.constraint_type: [copy.deepcopy(self.target_constraint)],
        }
        diff = SchemaDiffTableCompare.table_constraint_comp(
            source, target
        )[self.constraint_type]

        self.assertEqual(diff['changed'], [])
        self.assertEqual(len(diff['added']), 1)
        self.assertEqual(len(diff['deleted']), 1)
        self.assertEqual(diff['deleted'][0]['columns'],
                         self.expected_deleted_cols)
        self.assertEqual(diff['added'][0]['columns'],
                         self.expected_added_cols)
        self.assertEqual(diff['deleted'][0]['oid'],
                         self.target_constraint['oid'])
        if hasattr(self, 'expected_deleted_include'):
            self.assertEqual(diff['deleted'][0]['include'],
                             self.expected_deleted_include)
