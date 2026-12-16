##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import os
from pgadmin.utils.driver import DriverRegistry
from regression.python_test_utils.template_helper import file_as_template

from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils

DriverRegistry.load_modules()


class TestColumnForeignKeyGetConstraintCols(BaseTestGenerator):
    scenarios = [
        ("Test foreign key get constraint with no foreign key properties on"
         " the column", dict())
    ]

    def runTest(self):
        """ When there are no foreign key properties on the column, it returns
        an empty result """
        with test_utils.Database(self.server) as (connection, database_name):
            test_utils.create_table(self.server, database_name, "test_table")

            cursor = connection.cursor()
            cursor.execute("SELECT pg_class.oid as table_id, "
                           "pg_attribute.attnum as column_id "
                           "FROM pg_catalog.pg_class "
                           "join pg_catalog.pg_attribute on "
                           "attrelid=pg_class.oid "
                           "where pg_class.relname='test_table'"
                           " and pg_attribute.attname = 'some_column'")
            table_id, column_id = cursor.fetchone()

            self.versions_to_test = ['default']

            for version in self.versions_to_test:
                template_file = os.path.join(
                    os.path.dirname(__file__), "..", version,
                    "properties.sql"
                )
                template = file_as_template(template_file)

                sql = template.render(
                    tid=table_id,
                    cid=column_id)

                cursor = connection.cursor()
                cursor.execute(sql)
                fetch_result = cursor.fetchall()
                self.assertEqual(0, len(fetch_result))


class TestForeignKeyPartitionedReference(BaseTestGenerator):
    scenarios = [
        ("Foreign key referencing a partitioned table excludes internal "
         "partition constraints", dict())
    ]

    def runTest(self):
        with test_utils.Database(self.server) as (connection, _):
            cursor = connection.cursor()
            cursor.execute(
                "CREATE SCHEMA erd_part_test;"
                "CREATE TABLE erd_part_test.parent (id int PRIMARY KEY) "
                "PARTITION BY RANGE (id);"
                "CREATE TABLE erd_part_test.p1 "
                "PARTITION OF erd_part_test.parent "
                "FOR VALUES FROM (0) TO (10);"
                "CREATE TABLE erd_part_test.child "
                "(id int REFERENCES erd_part_test.parent (id));"
                "CREATE TABLE erd_part_test.pchild "
                "(id int REFERENCES erd_part_test.parent (id)) "
                "PARTITION BY RANGE (id);"
                "CREATE TABLE erd_part_test.pchild_p1 "
                "PARTITION OF erd_part_test.pchild "
                "FOR VALUES FROM (0) TO (10);"
            )
            connection.commit()

            cursor.execute(
                "SELECT relname, oid FROM pg_catalog.pg_class "
                "WHERE relnamespace = 'erd_part_test'::regnamespace "
                "AND relname IN ('parent', 'child', 'pchild')"
            )
            oids = dict(cursor.fetchall())

            cursor.execute(
                "SELECT current_setting('server_version_num')::int"
            )
            server_version = cursor.fetchone()[0]

            versions = ['default']
            if server_version >= 150000:
                versions.append('15_plus')
            if server_version >= 180000:
                versions.append('18_plus')

            for version in versions:
                template_file = os.path.join(
                    os.path.dirname(__file__), "..", version,
                    "properties.sql"
                )
                sql = file_as_template(template_file).render(
                    tid=oids['child']
                )
                cursor.execute(sql)
                rows = cursor.fetchall()
                self.assertEqual(1, len(rows))
                self.assertEqual('child_id_fkey', rows[0][1])

            nodes_file = os.path.join(
                os.path.dirname(__file__), "..", "default", "nodes.sql"
            )
            cursor.execute(
                file_as_template(nodes_file).render(tid=oids['child'])
            )
            node_rows = cursor.fetchall()
            self.assertEqual(1, len(node_rows))
            self.assertEqual('child_id_fkey', node_rows[0][1])

            fk_ref_file = os.path.join(
                os.path.dirname(__file__), "..", "..", "..", "tables",
                "sql", "default", "fk_ref_tables.sql"
            )
            cursor.execute(
                file_as_template(fk_ref_file).render(oid=oids['parent'])
            )
            ref_oids = {row[0] for row in cursor.fetchall()}
            self.assertEqual({oids['child'], oids['pchild']}, ref_oids)
