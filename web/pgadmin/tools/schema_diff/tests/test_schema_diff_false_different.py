##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Schema Diff tests for catalog details that do not change a table."""

import copy
import json
import secrets
import uuid

from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    schema_diff_table_utils import SchemaDiffTableCompare
from pgadmin.utils.route import BaseSocketTestGenerator, BaseTestGenerator
from regression.python_test_utils import test_utils

from . import test_schema_diff_triggers
from .utils import apply_sql_chunks


IDENTICAL = (
    'enum_column', 'typed_table', 'inherited_child', 'fk_index_order',
    'table_option_order', 'toast_option_order', 'index_option_order',
)
# Applying the generated SQL to the target must make these identical.
APPLIED_CHANGES = ('fillfactor_change', 'extra_option', 'toast_change',
                   'mixed_change', 'fk_recreated')
DIFFERENT = APPLIED_CHANGES + (
    'typed_table_change', 'column_type_change', 'parent_change',
    'fk_index_change', 'index_name_collision', 'trigger_name_collision',
)


def fixture_ddl(schema, source):
    type_schema = schema if source else 'diff_other'
    parent = 'parent_one' if source else 'parent_two'
    trigger_event = 'INSERT' if source else 'UPDATE'
    index_column = 'a' if source else 'b'
    fillfactor = 70 if source else 80
    extra_option = '' if source else ' WITH (parallel_workers = 2)'
    toast_threshold = 100 if source else 200
    table_options = ('fillfactor = 75', 'parallel_workers = 2')
    index_options = ('fillfactor = 70', 'deduplicate_items = off')
    on_delete = 'CASCADE' if source else 'RESTRICT'
    comment = 'new' if source else 'old'
    toast_options = ('toast.autovacuum_vacuum_threshold = 120',
                     'toast.autovacuum_vacuum_scale_factor = 0.2')
    if not source:
        table_options = table_options[::-1]
        toast_options = toast_options[::-1]
        index_options = index_options[::-1]

    ddl = f"""
        CREATE SCHEMA {schema};
        CREATE SCHEMA diff_other;
        CREATE TYPE public.enum_kind AS ENUM ('ready');
        CREATE TYPE public.row_kind AS (a integer);
        CREATE TYPE {schema}.typed_kind AS (a integer);
        CREATE TYPE diff_other.typed_kind AS (a integer);
        CREATE TYPE {schema}.column_kind AS ENUM ('ready');
        CREATE TYPE diff_other.column_kind AS ENUM ('ready');

        CREATE TABLE {schema}.enum_column (a public.enum_kind);
        CREATE TABLE {schema}.typed_table OF public.row_kind;
        CREATE TABLE {schema}.typed_table_change OF {type_schema}.typed_kind;
        CREATE TABLE {schema}.column_type_change (a {type_schema}.column_kind);

        CREATE TABLE public.parent_one (a integer);
        CREATE TABLE public.parent_two (a integer);
        CREATE TABLE {schema}.inherited_child () INHERITS (public.parent_one);
        CREATE TABLE {schema}.parent_change () INHERITS (public.{parent});

        CREATE TABLE {schema}.fk_parent (id integer PRIMARY KEY);
        CREATE TABLE {schema}.fk_index_order (
            parent_id integer REFERENCES {schema}.fk_parent
        );
        CREATE TABLE {schema}.fk_index_change (
            parent_id integer REFERENCES {schema}.fk_parent
        );

        CREATE TABLE {schema}.table_option_order (a integer)
            WITH ({', '.join(table_options)});
        CREATE TABLE {schema}.toast_option_order (a text)
            WITH ({', '.join(toast_options)});
        CREATE TABLE {schema}.index_option_order (a integer);
        CREATE INDEX option_idx ON {schema}.index_option_order (a)
            WITH ({', '.join(index_options)});

        CREATE TABLE {schema}.mixed_change (a public.enum_kind, b text)
            WITH ({', '.join(table_options)});
        COMMENT ON COLUMN {schema}.mixed_change.a IS '{comment}';
        CREATE TABLE {schema}.fk_recreated (
            parent_id integer CONSTRAINT recreated_fk
                REFERENCES {schema}.fk_parent ON DELETE {on_delete}
        );
        CREATE TABLE {schema}.fillfactor_change (a integer)
            WITH (fillfactor = {fillfactor});
        CREATE TABLE {schema}.extra_option (a integer){extra_option};
        CREATE TABLE {schema}.toast_change (a text)
            WITH (toast.autovacuum_vacuum_threshold = {toast_threshold});

        CREATE TABLE {schema}.index_name_collision (a integer, b integer);
        CREATE INDEX coveringindex
            ON {schema}.index_name_collision ({index_column});
        CREATE TABLE {schema}.trigger_name_collision (a integer);
        CREATE FUNCTION {schema}.keep_row() RETURNS trigger
            LANGUAGE plpgsql AS $$BEGIN RETURN NEW; END;$$;
        CREATE TRIGGER isdup BEFORE {trigger_event}
            ON {schema}.trigger_name_collision
            FOR EACH ROW EXECUTE FUNCTION {schema}.keep_row();
    """

    if source:
        ddl += f"""
            CREATE INDEX fk_change_idx
                ON {schema}.fk_index_change (parent_id);
        """
    else:
        ddl = 'CREATE TABLE public.oid_padding (a integer);\n' + ddl
        ddl += "CREATE TYPE diff_other.enum_kind AS ENUM ('ready');\n"

    indexes = ('fk_order_a', 'fk_order_b')
    for index in indexes if source else reversed(indexes):
        ddl += (f'CREATE INDEX {index} ON {schema}.fk_index_order '
                '(parent_id);\n'
                f'CREATE INDEX {index}_new ON {schema}.fk_recreated '
                '(parent_id);\n')
    return ddl


# Only new tables use the default, so this changes none of the tables.
OTHER_ACCESS_METHOD = """
    CREATE ACCESS METHOD other_heap TYPE TABLE HANDLER heap_tableam_handler;
    DO $$BEGIN EXECUTE pg_catalog.format(
        'ALTER DATABASE %I SET default_table_access_method = other_heap',
        pg_catalog.current_database()); END$$;
"""


class SchemaDiffFalseDifferentTestCase(BaseSocketTestGenerator):
    """Compare equivalent definitions and nearby real changes."""

    scenarios = [
        ('Compare tables across databases',
         dict(src='diff_src', tgt='diff_src')),
        ('Compare tables across schemas',
         dict(src='diff_src', tgt='diff_tgt')),
        ('Compare tables when the default access methods differ',
         dict(src='diff_src', tgt='diff_src',
              target_ddl=OTHER_ACCESS_METHOD)),
    ]
    SOCKET_NAMESPACE = '/schema_diff'
    target_ddl = ''
    compare = test_schema_diff_triggers.SchemaDiffTriggersTestCase.compare

    def setUp(self):
        super().setUp()
        suffix = uuid.uuid4().hex[:8]
        self.src_database = f'db_false_diff_src_{suffix}'
        self.tar_database = f'db_false_diff_tgt_{suffix}'

        self.addCleanup(self.drop_database, self.src_database)
        self.src_db_id = test_utils.create_database(self.server,
                                                    self.src_database)
        self.addCleanup(self.drop_database, self.tar_database)
        self.tar_db_id = test_utils.create_database(self.server,
                                                    self.tar_database)

        self.src_id = self.setup_schema(self.src_database, self.src, True)
        self.tgt_id = self.setup_schema(self.tar_database, self.tgt, False)

    def connect(self, database):
        return test_utils.get_db_connection(
            database, self.server['username'], self.server['db_password'],
            self.server['host'], self.server['port'], self.server['sslmode'])

    def drop_database(self, database):
        connection = self.connect(self.server['db'])
        try:
            test_utils.drop_database(connection, database)
        finally:
            connection.close()

    def setup_schema(self, database, schema, source):
        ddl = fixture_ddl(schema, source)
        if not source:
            ddl += self.target_ddl
        _, failed = apply_sql_chunks(self.server, database, [(schema, ddl)])
        self.assertFalse(failed, failed)
        with self.connect(database) as connection:
            with connection.cursor() as cursor:
                cursor.execute('SELECT %s::regnamespace::oid', (schema,))
                return cursor.fetchone()[0]

    def runTest(self):
        self.trans_id = str(secrets.randbelow(99998) + 1)
        response = self.tester.get(f'schema_diff/initialize/{self.trans_id}')
        self.assertEqual(response.status_code, 200)
        received = self.socket_client.get_received(self.SOCKET_NAMESPACE)
        self.assertEqual(received[0]['name'], 'connected')

        self.tester.post(
            f'schema_diff/server/connect/{self.server_id}',
            data=json.dumps({'password': self.server['db_password']}),
            content_type='html/json')
        for db_id in (self.src_db_id, self.tar_db_id):
            self.tester.post(
                f'schema_diff/database/connect/{self.server_id}/{db_id}')

        before = self.compare()
        for table in IDENTICAL:
            with self.subTest(table=table):
                row = before[table]
                sql = (row.get('diff_ddl') or '').strip()
                self.assertEqual(row['status'], 'Identical', sql)
                self.assertFalse(sql)

        # The type is named by its own schema, not by that of the table.
        for side, schema in (('source_ddl', self.src),
                             ('target_ddl', 'diff_other')):
            with self.subTest(side=side):
                self.assertIn(f'OF {schema}.typed_kind',
                              before['typed_table_change'][side])

        for table in DIFFERENT:
            with self.subTest(table=table):
                self.assertEqual(before[table]['status'], 'Different')

        chunks = []
        for table in APPLIED_CHANGES:
            with self.subTest(generated_sql=table):
                sql = (before[table].get('diff_ddl') or '').strip()
                self.assertTrue(sql, f'No SQL for {table}')
                chunks.append((table, sql))

        _, failed = apply_sql_chunks(self.server, self.tar_database, chunks)
        self.assertFalse(failed, failed)
        after = self.compare()
        for table in APPLIED_CHANGES:
            with self.subTest(after_apply=table):
                self.assertEqual(after[table]['status'], 'Identical',
                                 after[table].get('diff_ddl'))


class SchemaDiffFalseDifferentUnitTestCase(BaseTestGenerator):
    """Tables that could not be fetched completely are left as they are."""

    scenarios = [
        ('No tables', dict(source=False, target=False)),
        ('Table only in the source', dict(source={'t': {}}, target={})),
        ('Nothing fetched for the table', dict(
            source={'t': {'index': False, 'reloptions': None,
                          'columns': None, 'foreign_key': None}},
            target={'t': {'index': False}})),
    ]

    def setUp(self):
        # No server is needed.
        pass

    def runTest(self):
        source, target = copy.deepcopy((self.source, self.target))
        for tables in (source, target):
            SchemaDiffTableCompare._sort_storage_options(tables)
        SchemaDiffTableCompare._use_target_local_values(source, target)
        self.assertEqual((source, target), (self.source, self.target))
