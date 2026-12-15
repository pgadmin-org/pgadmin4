##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Each LLM database tool call opens its connection under a new prefixed
UUID4 id, so concurrent calls cannot share one (issue #11048)."""

import uuid
from unittest.mock import patch

import pgadmin.llm.tools.database as database
from pgadmin.utils.route import BaseTestGenerator


class _Stop(Exception):
    """Raised in place of opening the connection."""


class LLMDatabaseToolConnectionIdsTestCase(BaseTestGenerator):
    """Every tool that opens a connection asks for a new id each call."""

    scenarios = [
        ('execute_readonly_query', dict(
            call=lambda: database.execute_readonly_query(1, 1, 'SELECT 1'))),
        ('get_database_schema', dict(
            call=lambda: database.get_database_schema(1, 1))),
        ('get_table_columns', dict(
            call=lambda: database.get_table_columns(1, 1, 'public', 't'))),
        ('get_table_info', dict(
            call=lambda: database.get_table_info(1, 1, 'public', 't'))),
    ]

    def runTest(self):
        conn_ids = []

        def get_connection(sid, did, conn_id):
            conn_ids.append(conn_id)
            raise _Stop()

        with patch.object(database, '_get_connection',
                          side_effect=get_connection):
            for _ in range(2):
                with self.assertRaises(_Stop):
                    self.call()

        self.assertEqual(len(conn_ids), 2)
        self.assertNotEqual(conn_ids[0], conn_ids[1])
        prefix = database._CONN_ID_PREFIX
        for conn_id in conn_ids:
            self.assertTrue(conn_id.startswith(prefix), conn_id)
            self.assertEqual(uuid.UUID(hex=conn_id[len(prefix):]).version, 4)
