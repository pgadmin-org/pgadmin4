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


class TestPartitionedForeignKeyConstraints(BaseTestGenerator):
    scenarios = [
        ("Test foreign key queries exclude same-table partition copies "
         "while keeping inherited partition foreign keys", dict())
    ]

    def runTest(self):
        if self.server_information['server_version'] < 120000:
            self.skipTest('Requires PostgreSQL 12 or later.')

        server_version = self.server_information['server_version']
        if server_version >= 180000:
            props_version = '18_plus'
        elif server_version >= 150000:
            props_version = '15_plus'
        else:
            props_version = '12_plus'

        with test_utils.Database(self.server) as (connection, _):
            cursor = connection.cursor()
            cursor.execute("""
                CREATE TABLE fk_parent (id int PRIMARY KEY)
                PARTITION BY RANGE (id);
                CREATE TABLE fk_p1 PARTITION OF fk_parent
                FOR VALUES FROM (0) TO (10);
                CREATE TABLE fk_p2 PARTITION OF fk_parent
                FOR VALUES FROM (10) TO (20);
                CREATE TABLE fk_child (
                    id int PRIMARY KEY,
                    parent_id int REFERENCES fk_parent (id)
                );

                CREATE TABLE fk_plain (id int PRIMARY KEY);
                CREATE TABLE fk_pr2 (
                    id int REFERENCES fk_plain (id),
                    x int
                ) PARTITION BY RANGE (x);
                CREATE TABLE fk_pr2a PARTITION OF fk_pr2
                FOR VALUES FROM (0) TO (10);
            """)
            connection.commit()

            cursor.execute("""
                SELECT relname, oid
                FROM pg_catalog.pg_class
                WHERE relname IN ('fk_child', 'fk_pr2a')
            """)
            table_oids = dict(cursor.fetchall())

            nodes_tpl = file_as_template(os.path.join(
                os.path.dirname(__file__), "..", "12_plus", "nodes.sql"
            ))
            props_tpl = file_as_template(os.path.join(
                os.path.dirname(__file__), "..", props_version,
                "properties.sql"
            ))

            # Referencing a partitioned table should return only 1 FK
            for tpl in (nodes_tpl, props_tpl):
                cursor.execute(tpl.render(tid=table_oids['fk_child']))
                self.assertEqual(1, len(cursor.fetchall()))

            # A partition inheriting a FK should still list its 1 FK
            for tpl in (nodes_tpl, props_tpl):
                cursor.execute(tpl.render(tid=table_oids['fk_pr2a']))
                self.assertEqual(1, len(cursor.fetchall()))

            # Creating an unnamed FK to a partitioned table should resolve to
            # the parent constraint, not one of its per-partition copies
            cursor.execute("""
                ALTER TABLE fk_child ADD COLUMN parent_id2 int;
                ALTER TABLE fk_child
                    ADD FOREIGN KEY (parent_id2) REFERENCES fk_parent (id);
            """)
            connection.commit()

            oid_tpl = file_as_template(os.path.join(
                os.path.dirname(__file__), "..", "12_plus",
                "get_oid_with_transaction.sql"
            ))
            cursor.execute(oid_tpl.render(tid=table_oids['fk_child']))
            row = cursor.fetchone()
            self.assertEqual('fk_child_parent_id2_fkey', row[1])
