##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Schema Diff tests for a view that has to be dropped and created again.

Dropping the view also drops its rules and triggers, so applying the script
must leave the target with the rules and triggers of the source, including
ones that are the same on both sides (#11252).
"""

import json
import secrets
import uuid

from pgadmin.utils.route import BaseSocketTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils


def view_ddl(schema, source):
    """
    Build the DDL of one schema with a view whose columns differ between the
    source and the target, and rules and triggers that are the same,
    different, or only on one side. Some of the target's ones use the column
    that the source does not have.

    :param schema: Quoted name of the schema
    :param source: True for the source of the comparison
    :return: The DDL
    """
    view = f'{schema}."Recreated view"'
    columns = '1 AS a' if source else '1 AS a, 2 AS b'
    statements = [
        f'CREATE SCHEMA {schema}',
        f'CREATE FUNCTION {schema}.trig_fn() RETURNS trigger '
        'LANGUAGE plpgsql AS $$BEGIN RETURN NEW; END$$',
        f'CREATE FUNCTION {schema}.other_fn() RETURNS trigger '
        'LANGUAGE plpgsql AS $$BEGIN RETURN NULL; END$$',
        f'CREATE VIEW {view} AS SELECT {columns}',
        f'CREATE TRIGGER same_trig INSTEAD OF INSERT ON {view} '
        f'FOR EACH ROW EXECUTE FUNCTION {schema}.trig_fn()',
        f"COMMENT ON TRIGGER same_trig ON {view} IS 'same'",
        f'CREATE TRIGGER column_trig AFTER UPDATE OF a ON {view} '
        f'FOR EACH STATEMENT EXECUTE FUNCTION {schema}.trig_fn()',
        f'CREATE TRIGGER changed_trig INSTEAD OF UPDATE ON {view} '
        f'FOR EACH ROW EXECUTE FUNCTION {schema}.'
        f"{'other_fn' if source else 'trig_fn'}()",
        f'CREATE RULE same_rule AS ON DELETE TO {view} '
        'WHERE old.a = 0 DO INSTEAD NOTHING',
        f"COMMENT ON RULE same_rule ON {view} IS 'same'",
        f'CREATE RULE changed_rule AS ON UPDATE TO {view} '
        f"WHERE old.{'a' if source else 'b'} = 1 DO INSTEAD NOTHING",
    ]
    if source:
        statements += [
            f'CREATE TRIGGER source_trig INSTEAD OF DELETE ON {view} '
            f'FOR EACH ROW EXECUTE FUNCTION {schema}.trig_fn()',
            f'CREATE RULE source_rule AS ON INSERT TO {view} '
            'WHERE new.a = 2 DO INSTEAD NOTHING',
        ]
    else:
        statements += [
            f'CREATE TRIGGER target_trig AFTER UPDATE OF b ON {view} '
            f'FOR EACH STATEMENT EXECUTE FUNCTION {schema}.trig_fn()',
            f'CREATE RULE target_rule AS ON INSERT TO {view} '
            'WHERE new.b = 2 DO INSTEAD NOTHING',
        ]
    return ';\n'.join(statements)


class SchemaDiffViewRecreateTestCase(BaseSocketTestGenerator):
    """ This class will test the script Schema Diff generates for a view
    that has to be recreated. """
    scenarios = [
        ('Compare a recreated view across databases',
         dict(src='recreate', tgt='recreate')),
        ('Compare a recreated view across schemas',
         dict(src='"S.rc"', tgt='"T.""gt"')),
    ]
    SOCKET_NAMESPACE = '/schema_diff'

    def setUp(self):
        super().setUp()
        self.src_database = "db_view_src_%s" % str(uuid.uuid4())[1:8]
        self.tar_database = "db_view_tar_%s" % str(uuid.uuid4())[1:8]

        self.src_db_id = utils.create_database(self.server, self.src_database)
        self.tar_db_id = utils.create_database(self.server, self.tar_database)

        self.server = parent_node_dict["server"][-1]["server"]
        self.server_id = parent_node_dict["server"][-1]["server_id"]

        self.src_id = self.setup_schema(self.src_database, self.src, True)
        self.tgt_id = self.setup_schema(self.tar_database, self.tgt, False)

    def setup_schema(self, database, schema, source):
        self.execute_sql(database, view_ddl(schema, source))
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

        :return: The compared view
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
        return next(row for row in response
                    if row['type'] == 'view' and
                    row['title'] == 'Recreated view')

    def definitions(self, database, schema):
        """
        Read the rules and triggers of the view from the catalogs, with the
        name of the source schema replaced by that of the target schema.

        :return: Sorted definitions and comments
        """
        rows = self.execute_sql(database, f"""
            SELECT pg_get_triggerdef(oid),
                   obj_description(oid, 'pg_trigger')
            FROM pg_trigger
            WHERE tgrelid = '{schema}."Recreated view"'::regclass
              AND NOT tgisinternal
            UNION ALL
            SELECT pg_get_ruledef(oid), obj_description(oid, 'pg_rewrite')
            FROM pg_rewrite
            WHERE ev_class = '{schema}."Recreated view"'::regclass
              AND rulename <> '_RETURN'
            ORDER BY 1
        """)
        return [(ddl.replace(schema + '.', self.tgt + '.'), desc)
                for ddl, desc in rows]

    def runTest(self):
        """ This function will apply the script of the view. """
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

        row = self.compare()
        self.assertEqual(row['status'], 'Different')
        sql = row['diff_ddl']
        self.assertIn('DROP VIEW', sql)
        self.execute_sql(self.tar_database, sql)

        self.assertEqual(self.definitions(self.src_database, self.src),
                         self.definitions(self.tar_database, self.tgt))
        # A rule on a view still compares as different between schemas with
        # different names, even when it is the same.
        if self.src == self.tgt:
            self.assertEqual(self.compare()['status'], 'Identical')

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
