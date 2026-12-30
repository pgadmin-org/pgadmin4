##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The SQL of a partitioned table must include the partitions of its
partitions, at every level, and leave out the triggers they inherit, so that
running it recreates the whole tree."""

import json
import uuid

from pgadmin.browser.server_groups.servers.databases.schemas.tests import \
    utils as schema_utils
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils
from . import utils as tables_utils


class TableNestedPartitionsSqlTestCase(BaseTestGenerator):
    """Run the generated SQL and compare the partition trees."""

    scenarios = [
        ('Partitions of a partition are included',
         dict(partitions=[
             "{t}_a PARTITION OF {t} FOR VALUES FROM (0) TO (10) "
             "PARTITION BY LIST (b)",
             "{t}_a1 PARTITION OF {t}_a FOR VALUES IN (1)",
             "{t}_a2 PARTITION OF {t}_a DEFAULT",
             "{t}_b PARTITION OF {t} FOR VALUES FROM (10) TO (20)"])),
        ('Every level is included, with quoted names',
         dict(partitions=[
             "{t}_a PARTITION OF {t} FOR VALUES FROM (0) TO (10) "
             "PARTITION BY LIST (b)",
             "\"{t} A 1\" PARTITION OF {t}_a FOR VALUES IN (1) "
             "PARTITION BY HASH (a)",
             "{t}_h0 PARTITION OF \"{t} A 1\" "
             "FOR VALUES WITH (MODULUS 2, REMAINDER 0)",
             "{t}_h1 PARTITION OF \"{t} A 1\" "
             "FOR VALUES WITH (MODULUS 2, REMAINDER 1)"])),
        ('A partitioned partition without partitions of its own',
         dict(partitions=[
             "{t}_a PARTITION OF {t} FOR VALUES FROM (0) TO (10) "
             "PARTITION BY LIST (b)",
             "{t}_b PARTITION OF {t} FOR VALUES FROM (10) TO (20)"])),
        ('Inherited triggers are not created again',
         dict(partitions=[
             "{t}_a PARTITION OF {t} FOR VALUES FROM (0) TO (10) "
             "PARTITION BY LIST (b)",
             "{t}_a1 PARTITION OF {t}_a FOR VALUES IN (1)",
             "{t}_b PARTITION OF {t} FOR VALUES FROM (10) TO (20)"],
             triggers=['{t}', '{t}_a', '{t}_a1'])),
        ('Partitions with only TOAST vacuum settings',
         dict(partitions=[
             "{t}_a PARTITION OF {t} FOR VALUES FROM (0) TO (10) "
             "PARTITION BY LIST (b)",
             "{t}_a1 PARTITION OF {t}_a FOR VALUES IN (1) "
             "WITH (toast.autovacuum_vacuum_threshold = 100, "
             "toast.autovacuum_freeze_min_age = 200)"])),
    ]

    def setUp(self):
        self.db_name = parent_node_dict["database"][-1]["db_name"]
        schema_info = parent_node_dict["schema"][-1]
        self.server_id = schema_info["server_id"]
        self.db_id = schema_info["db_id"]
        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.server_id, self.db_id)
        if not db_con['data']["connected"]:
            raise Exception("Could not connect to database to add a table.")

        self.schema_id = schema_info["schema_id"]
        self.schema_name = schema_info["schema_name"]
        if not schema_utils.verify_schemas(self.server, self.db_name,
                                           self.schema_name):
            raise Exception("Could not find the schema to add a table.")

        self.table_name = "test_nested_part_%s" % (str(uuid.uuid4())[1:8])
        self.table = '{0}.{1}'.format(self.schema_name, self.table_name)
        self._query("CREATE TABLE {0} (a integer, b integer, c text) "
                    "PARTITION BY RANGE (a)".format(self.table))
        for partition in self.partitions:
            self._query("SET search_path = {0}; CREATE TABLE {1}".format(
                self.schema_name, partition.format(t=self.table_name)))
        for idx, name in enumerate(getattr(self, 'triggers', [])):
            self._query(
                "CREATE TRIGGER trg_{0} BEFORE UPDATE ON {1}.{2} "
                "FOR EACH ROW EXECUTE FUNCTION "
                "pg_catalog.suppress_redundant_updates_trigger()".format(
                    idx, self.schema_name,
                    name.format(t=self.table_name)))
        self.table_id = self._query(
            "SELECT '{0}'::regclass::oid".format(self.table))[0][0]

    def _query(self, sql):
        connection = utils.get_db_connection(self.db_name,
                                             self.server['username'],
                                             self.server['db_password'],
                                             self.server['host'],
                                             self.server['port'],
                                             self.server['sslmode'])
        try:
            pg_cursor = connection.cursor()
            pg_cursor.execute(sql)
            result = pg_cursor.fetchall() if pg_cursor.description else None
            connection.commit()
            return result
        finally:
            connection.close()

    def _partition_tree(self):
        return self._query(
            "SELECT t.relid::regclass::text, t.parentrelid::regclass::text, "
            "t.level, pg_catalog.pg_get_expr(c.relpartbound, c.oid), "
            "pg_catalog.pg_get_partkeydef(c.oid), "
            "(SELECT pg_catalog.array_agg(o ORDER BY o) "
            "FROM pg_catalog.unnest(tst.reloptions) o) "
            "FROM pg_catalog.pg_partition_tree('{0}') t "
            "JOIN pg_catalog.pg_class c ON c.oid = t.relid "
            "LEFT JOIN pg_catalog.pg_class tst ON tst.oid = c.reltoastrelid "
            "ORDER BY 1".format(self.table))

    def _triggers(self):
        return self._query(
            "SELECT tg.tgrelid::regclass::text, tg.tgname, tg.tgparentid <> 0 "
            "FROM pg_catalog.pg_partition_tree('{0}') t "
            "JOIN pg_catalog.pg_trigger tg ON tg.tgrelid = t.relid "
            "ORDER BY 1, 2".format(self.table))

    def runTest(self):
        expected = self._partition_tree()
        expected_triggers = self._triggers()
        self.assertEqual(len(expected), len(self.partitions) + 1)

        self.url = '/browser/table/sql/'
        response = tables_utils.api_get(self)
        self.assertEqual(response.status_code, 200)
        sql = json.loads(response.data.decode('utf-8'))
        self.assertEqual(sql.count('-- Partitions SQL'), 1)

        self._query("DROP TABLE {0}".format(self.table))
        self._query(sql)
        self.assertEqual(self._partition_tree(), expected)
        self.assertEqual(self._triggers(), expected_triggers)

    def tearDown(self):
        self._query("DROP TABLE IF EXISTS {0}".format(self.table))
        database_utils.disconnect_database(self, self.server_id, self.db_id)
