##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################


import json
import uuid

from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils


class GrantWizardSchemaPrivilegesTestCase(BaseTestGenerator):
    """
    The Grant Wizard lists schemas and grants privileges on them, so that a
    role can be given USAGE on the schema as well as the objects in it.
    """

    scenarios = [
        ('Schemas are listed under the database node',
         dict(check='list_from_database')),
        ('Schemas are listed under the schema node',
         dict(check='list_from_schema')),
        ('SQL to grant USAGE and CREATE on a schema',
         dict(check='sql')),
        ('SQL for a schema and a table keeps the privileges apart',
         dict(check='sql_mixed')),
        ('Grant USAGE on a schema',
         dict(check='grant')),
    ]

    def setUp(self):
        super().setUp()
        self.database_info = parent_node_dict["database"][-1]
        self.db_name = self.database_info["db_name"]
        self.did = self.database_info["db_id"]
        self.sid = parent_node_dict["server"][-1]["server_id"]

        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.sid, self.did)
        if not db_con['data']["connected"]:
            raise Exception("Could not connect to database.")

        # A name that needs quoting, to make sure it is quoted correctly.
        self.schema_name = "Wizard Schema %s" % str(uuid.uuid4())[1:8]
        self.role_name = "wizard_role_%s" % str(uuid.uuid4())[1:8]

        self.connection = utils.get_db_connection(
            self.db_name,
            self.server['username'],
            self.server['db_password'],
            self.server['host'],
            self.server['port'],
            self.server['sslmode'])
        utils.set_isolation_level(self.connection, 0)
        cursor = self.connection.cursor()
        cursor.execute('CREATE ROLE "%s"' % self.role_name)
        try:
            cursor.execute('CREATE SCHEMA "%s"' % self.schema_name)
            cursor.execute('REVOKE ALL ON SCHEMA "%s" FROM PUBLIC' %
                           self.schema_name)
            cursor.execute("SELECT oid FROM pg_catalog.pg_namespace "
                           "WHERE nspname = %s", (self.schema_name,))
            self.schema_id = cursor.fetchone()[0]
        except Exception:
            # tearDown is not run when setUp fails, so clean up here.
            cursor.execute('DROP SCHEMA IF EXISTS "%s"' % self.schema_name)
            cursor.execute('DROP ROLE "%s"' % self.role_name)
            self.connection.close()
            raise

    def _body(self, privileges):
        return {
            'objects': [{
                'selected': True,
                'name': self.schema_name,
                'name_with_args': self.schema_name,
                'nspname': self.schema_name,
                'object_type': 'Schema',
            }],
            'acl': [{
                'grantee': self.role_name,
                'grantor': self.server['username'],
                'privileges': [
                    {'privilege_type': p, 'privilege': True,
                     'with_grant': False} for p in privileges
                ],
            }],
        }

    def _has_usage(self):
        cursor = self.connection.cursor()
        cursor.execute("SELECT pg_catalog.has_schema_privilege(%s, %s, "
                       "'USAGE')", (self.role_name, self.schema_name))
        return cursor.fetchone()[0]

    def _schema_rows(self, response):
        self.assertEqual(response.status_code, 200)
        rows = json.loads(response.data.decode('utf-8'))['result']
        return [r for r in rows if r['object_type'] == 'Schema']

    def runTest(self):
        base = '/grant_wizard/'
        ids = '%s/%s/' % (self.sid, self.did)

        if self.check == 'list_from_database':
            response = self.tester.get(
                '%s%s%s/database/' % (base, ids, self.did))
            names = [r['name'] for r in self._schema_rows(response)]
            self.assertIn(self.schema_name, names)
            self.assertEqual(len(names), len(set(names)))

        elif self.check == 'list_from_schema':
            response = self.tester.get(
                '%s%s%s/schema/' % (base, ids, self.schema_id))
            rows = self._schema_rows(response)
            self.assertEqual([r['name'] for r in rows], [self.schema_name])
            self.assertEqual(rows[0]['nspname'], self.schema_name)

        elif self.check == 'sql':
            response = self.tester.post(
                '%ssql/%s' % (base, ids),
                data=json.dumps(self._body(['U', 'C'])),
                content_type='html/json')
            self.assertEqual(response.status_code, 200)
            sql = json.loads(response.data.decode('utf-8'))['data']
            # Both privileges are all the privileges a schema has.
            self.assertIn('GRANT ALL ON SCHEMA "%s" TO %s;' % (
                self.schema_name, self.role_name), sql)

            response = self.tester.post(
                '%ssql/%s' % (base, ids),
                data=json.dumps(self._body(['U'])),
                content_type='html/json')
            sql = json.loads(response.data.decode('utf-8'))['data']
            self.assertIn('GRANT USAGE ON SCHEMA "%s" TO %s;' % (
                self.schema_name, self.role_name), sql)

        elif self.check == 'sql_mixed':
            body = self._body(['r', 'C'])
            body['objects'].append({
                'selected': True,
                'name': 'some_table',
                'name_with_args': 'some_table',
                'nspname': self.schema_name,
                'object_type': 'Table',
            })
            response = self.tester.post(
                '%ssql/%s' % (base, ids), data=json.dumps(body),
                content_type='html/json')
            self.assertEqual(response.status_code, 200)
            sql = json.loads(response.data.decode('utf-8'))['data']
            # SELECT only goes to the table and CREATE only to the schema.
            self.assertIn('GRANT SELECT ON TABLE "%s".some_table TO %s;' % (
                self.schema_name, self.role_name), sql)
            self.assertIn('GRANT CREATE ON SCHEMA "%s" TO %s;' % (
                self.schema_name, self.role_name), sql)
            self.assertNotIn('SELECT ON SCHEMA', sql)
            self.assertNotIn('CREATE ON TABLE', sql)

            # A table privilege alone generates nothing for the schema.
            response = self.tester.post(
                '%ssql/%s' % (base, ids),
                data=json.dumps(self._body(['r'])),
                content_type='html/json')
            sql = json.loads(response.data.decode('utf-8'))['data']
            self.assertNotIn('ON SCHEMA', sql)

        elif self.check == 'grant':
            self.assertFalse(self._has_usage())
            response = self.tester.post(
                '%s%s' % (base, ids),
                data=json.dumps(self._body(['U'])),
                content_type='html/json',
                follow_redirects=True)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(self._has_usage())

    def tearDown(self):
        cursor = self.connection.cursor()
        cursor.execute('DROP SCHEMA "%s"' % self.schema_name)
        cursor.execute('DROP ROLE "%s"' % self.role_name)
        self.connection.close()
        database_utils.disconnect_database(self, self.sid, self.did)
