##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Schema Diff tests for triggers that differ.

Applying the script that Schema Diff generates for a trigger must leave the
target with the same trigger as the source. It must never only drop the
trigger, or lose a part of its definition (#11175).
"""

import json
import secrets
import uuid

from pgadmin.utils.route import BaseSocketTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils


UPDATE = 'AFTER UPDATE OF a ON {table} FOR EACH ROW'
INSERT = 'BEFORE INSERT ON {table} FOR EACH ROW'
CONSTRAINT = 'CONSTRAINT AFTER INSERT ON {table}'
ROW = ' FOR EACH ROW'
ARGS = r"'', 'O''Brien', '\000', 'a\b', 'é', E'a\nb', ''"
FUNCTION = '"Fn.""Name"'
OTHER_FUNCTION = 'other_fn'

# Relation, then the clauses of its trigger in the source and in the target,
# None if there is no trigger.
CASES = [
    ('changed', UPDATE, 'AFTER UPDATE OF b ON {table}' + ROW),
    ('removed', 'AFTER UPDATE ON {table}' + ROW, UPDATE),
    ('dropped', UPDATE, UPDATE),
    ('reordered', 'AFTER UPDATE OF a, b ON {table}' + ROW,
     'AFTER UPDATE OF a, b ON {table}' + ROW),
    ('arguments', UPDATE, UPDATE),
    ('deferred', CONSTRAINT + ' DEFERRABLE INITIALLY DEFERRED' + ROW,
     CONSTRAINT + ' DEFERRABLE' + ROW),
    ('deferrable', CONSTRAINT + ' DEFERRABLE' + ROW, CONSTRAINT + ROW),
    ('events', 'CONSTRAINT AFTER INSERT OR DELETE ON {table}' + ROW,
     CONSTRAINT + ROW),
    ('referenced', CONSTRAINT + ' FROM {schema}.other_table' + ROW,
     CONSTRAINT + ROW),
    ('transition', 'AFTER UPDATE ON {table} REFERENCING OLD TABLE AS o '
     'NEW TABLE AS n', 'AFTER UPDATE ON {table} REFERENCING OLD TABLE AS x'),
    ('when_added', UPDATE + ' WHEN (new.a > 0)', UPDATE),
    ('when_removed', UPDATE, UPDATE + ' WHEN (new.a > 0)'),
    ('when_changed', UPDATE + ' WHEN (new.a > 1)',
     UPDATE + ' WHEN (new.a > 0)'),
    ('truncated', 'AFTER INSERT OR TRUNCATE ON {table}',
     'AFTER INSERT ON {table}'),
    ('disabled', UPDATE, INSERT),
    ('turned_off', UPDATE, UPDATE),
    ('turned_on', UPDATE, UPDATE),
    ('replica', UPDATE, UPDATE),
    ('always_on', UPDATE, UPDATE),
    ('added_comment', UPDATE, UPDATE),
    ('changed_comment', UPDATE, UPDATE),
    ('removed_comment', UPDATE, UPDATE),
    ('Odd.Table', INSERT, UPDATE),
    ('partitioned', UPDATE, INSERT),
    ('view_trigger', 'INSTEAD OF INSERT ON {table}' + ROW,
     'INSTEAD OF UPDATE ON {table}' + ROW),
    ('external_fn', UPDATE, INSERT),
    ('external_schema', UPDATE, UPDATE),
    ('target_schema', CONSTRAINT + ' FROM {target}.other_table' + ROW,
     CONSTRAINT + ' FROM {target}.other_table' + ROW),
    ('view_external', 'INSTEAD OF INSERT ON {table}' + ROW,
     'INSTEAD OF INSERT ON {table}' + ROW),
    ('view_target', 'INSTEAD OF INSERT ON {table}' + ROW,
     'INSTEAD OF INSERT ON {table}' + ROW),
    ('function_only', UPDATE, UPDATE),
    ('source_only', UPDATE, None),
    ('target_only', None, UPDATE),
    ('new_table', UPDATE, None),
    ('tgattr', UPDATE, None),
]
IDENTICAL = {'dropped', 'reordered', 'target_schema', 'view_target'}
METADATA = {'turned_off', 'turned_on', 'replica', 'always_on',
            'added_comment', 'changed_comment', 'removed_comment'}


def trigger_ddl(schema, target, source):
    """
    Build the DDL of one schema with a relation and a trigger for every case.

    :param schema: Quoted name of the schema
    :param target: Quoted name of the target schema of the comparison
    :param source: True for the source of the comparison
    :return: The DDL
    """
    statements = ['CREATE SCHEMA shared', 'CREATE SCHEMA other_shared']
    functions = [f'shared.{FUNCTION}', f'other_shared.{FUNCTION}']
    # The source also has the target schema, for triggers that use it.
    for name in sorted({schema, target}):
        statements += [f'CREATE SCHEMA {name}',
                       f'CREATE TABLE {name}.other_table (a int, b int)']
        functions += [f'{name}.{FUNCTION}', f'{name}.{OTHER_FUNCTION}']
    for function in functions:
        statements.append(
            f'CREATE FUNCTION {function}() RETURNS trigger '
            'LANGUAGE plpgsql AS $$BEGIN RETURN NEW; END$$')

    modes = {'turned_on': 'DISABLE'}
    if source:
        modes = {'disabled': 'DISABLE', 'turned_off': 'DISABLE',
                 'replica': 'ENABLE REPLICA', 'always_on': 'ENABLE ALWAYS'}
    comments = (('added_comment', 'changed_comment', 'disabled') if source
                else ('changed_comment', 'removed_comment'))
    for name, src, tgt in CASES:
        if name == 'new_table' and not source:
            continue
        table = f'{schema}."{name}"'
        columns = 'a int, b int'
        if name == 'reordered' and source:
            columns = 'b int, a int'
        if name == 'dropped' and source:
            columns = 'gone int, ' + columns
        if name.startswith('view_'):
            statements.append(f'CREATE VIEW {table} AS SELECT 1 AS a')
        else:
            partition = (' PARTITION BY RANGE (a)'
                         if name == 'partitioned' else '')
            statements.append(f'CREATE TABLE {table} ({columns}){partition}')
        if name == 'dropped' and source:
            statements.append(f'ALTER TABLE {table} DROP COLUMN gone')
        if name == 'partitioned':
            statements.append(f'CREATE TABLE {schema}.partition_1 PARTITION '
                              f'OF {table} FOR VALUES FROM (1) TO (9)')

        clause = src if source else tgt
        if clause is None:
            continue
        clause = clause.format(table=table, schema=schema, target=target)
        kind = 'CONSTRAINT ' if clause.startswith('CONSTRAINT ') else ''
        function = f'{schema}.{FUNCTION}'
        if name == 'external_fn':
            function = f'shared.{FUNCTION}'
        elif name in ('external_schema', 'view_external'):
            function = f"{'shared' if source else 'other_shared'}.{FUNCTION}"
        elif name in ('target_schema', 'view_target'):
            function = f'{target}.{FUNCTION}'
        elif name == 'function_only' and source:
            function = f'{schema}.{OTHER_FUNCTION}'
        args = "'keep'" if name == 'disabled' else ''
        if name == 'arguments':
            args = ARGS if source else "'old'"
        # The name of a trigger can be the same as that of a property.
        trigger = 'tgattr' if name == 'tgattr' else '"My.Trigger"'
        statements.append(
            f'CREATE {kind}TRIGGER {trigger} {clause[len(kind):]} '
            f'EXECUTE FUNCTION {function}({args})')
        if name in modes:
            statements.append(f'ALTER TABLE {table} {modes[name]} '
                              'TRIGGER "My.Trigger"')
        if name in comments:
            comment = 'new' if source else 'old'
            statements.append(f'COMMENT ON TRIGGER "My.Trigger" ON {table} '
                              f"IS '{comment}'")
    return ';\n'.join(statements)


class SchemaDiffTriggersTestCase(BaseSocketTestGenerator):
    """ This class will test the scripts Schema Diff generates for
    triggers. """
    scenarios = [
        ('Compare triggers across databases', dict(src='trig', tgt='trig')),
        ('Compare triggers across schemas',
         dict(src='"S.rc"', tgt='"T.""gt"')),
    ]
    SOCKET_NAMESPACE = '/schema_diff'

    def setUp(self):
        super().setUp()
        self.src_database = "db_trigger_src_%s" % str(uuid.uuid4())[1:8]
        self.tar_database = "db_trigger_tar_%s" % str(uuid.uuid4())[1:8]

        self.src_db_id = utils.create_database(self.server, self.src_database)
        self.tar_db_id = utils.create_database(self.server, self.tar_database)

        self.server = parent_node_dict["server"][-1]["server"]
        self.server_id = parent_node_dict["server"][-1]["server_id"]

        self.src_id = self.setup_schema(self.src_database, self.src, True)
        self.tgt_id = self.setup_schema(self.tar_database, self.tgt, False)

    def setup_schema(self, database, schema, source):
        self.execute_sql(database, trigger_ddl(schema, self.tgt, source))
        return self.execute_sql(database, f"SELECT '{schema}'::regnamespace"
                                "::oid")[0][0]

    def execute_sql(self, db_name, sql):
        connection = utils.get_db_connection(db_name,
                                             self.server['username'],
                                             self.server['db_password'],
                                             self.server['host'],
                                             self.server['port'],
                                             self.server['sslmode'])
        with connection:
            with connection.cursor() as cursor:
                cursor.execute(sql)
                if cursor.description:
                    return cursor.fetchall()

    def compare(self):
        """
        Compare the test databases, or only their test schemas when those
        have different names.

        :return: Compared tables and views by name
        """
        data = {
            'trans_id': self.trans_id,
            'source_sid': self.server_id,
            'source_did': self.src_db_id,
            'target_sid': self.server_id,
            'target_did': self.tar_db_id,
            'ignore_owner': 0,
            'ignore_whitespaces': 0,
            'ignore_tablespace': 0,
            'ignore_grants': 0
        }
        event = 'compare_database'
        if self.src != self.tgt:
            event = 'compare_schema'
            data.update(source_scid=self.src_id, target_scid=self.tgt_id)
        self.socket_client.emit(event, data, namespace=self.SOCKET_NAMESPACE)
        received = self.socket_client.get_received(self.SOCKET_NAMESPACE)
        response = received[-1]['args'][0]
        self.assertEqual(received[-1]['name'], event + '_success', response)
        return {row['title']: row for row in response
                if row['type'] in ('table', 'view')}

    def definitions(self, database, schema):
        """
        Read the triggers from the catalogs, with the name of the source
        schema replaced by that of the target schema.

        :return: Definition, enabled state and comment by relation name
        """
        rows = self.execute_sql(database, f"""
            SELECT relname, pg_get_triggerdef(t.oid), tgenabled,
                   obj_description(t.oid, 'pg_trigger')
            FROM pg_trigger t JOIN pg_class c ON c.oid = tgrelid
            WHERE relnamespace = '{schema}'::regnamespace
              AND NOT tgisinternal
        """)
        return {name: (ddl.replace(schema + '.', self.tgt + '.'), mode, desc)
                for name, ddl, mode, desc in rows}

    def runTest(self):
        """ This function will apply the script of every trigger. """
        self.trans_id = str(secrets.choice(range(1, 99999)))
        response = self.tester.get(
            'schema_diff/initialize/{}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)

        received = self.socket_client.get_received(self.SOCKET_NAMESPACE)
        self.assertEqual(received[0]['name'], 'connected')

        self.tester.post(
            'schema_diff/server/connect/{}'.format(self.server_id),
            data=json.dumps({'password': self.server['db_password']}),
            content_type='html/json')
        self.tester.post('schema_diff/database/connect/{0}/{1}'.format(
            self.server_id, self.src_db_id))
        self.tester.post('schema_diff/database/connect/{0}/{1}'.format(
            self.server_id, self.tar_db_id))

        before = self.compare()
        expected = self.definitions(self.src_database, self.src)
        for name, _, _ in CASES:
            with self.subTest(table=name):
                row = before[name]
                sql = row.get('diff_ddl') or ''
                if name in IDENTICAL:
                    self.assertEqual(row['status'], 'Identical', sql)
                    self.assertFalse(sql.strip())
                    continue
                self.assertEqual(row['status'], 'Source Only'
                                 if name == 'new_table' else 'Different')
                if name in METADATA:
                    self.assertNotIn('DROP TRIGGER', sql)
                self.execute_sql(self.tar_database, sql)

        actual = self.definitions(self.tar_database, self.tgt)
        after = self.compare()
        for name, _, _ in CASES:
            with self.subTest(result=name):
                self.assertEqual(expected.get(name), actual.get(name))
                self.assertEqual(after[name]['status'], 'Identical')
        # PostgreSQL clones the trigger of a partitioned table.
        self.assertEqual(expected['partition_1'], actual.get('partition_1'))

    def tearDown(self):
        """This function drops the added databases"""
        super().tearDown()
        for db_name in (self.src_database, self.tar_database):
            connection = utils.get_db_connection(self.server['db'],
                                                 self.server['username'],
                                                 self.server['db_password'],
                                                 self.server['host'],
                                                 self.server['port'],
                                                 self.server['sslmode'])
            utils.drop_database(connection, db_name)
