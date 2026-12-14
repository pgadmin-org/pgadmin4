##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Check that the dependencies query only includes the view rewrite-rule
branch when the id passed in is the relation's own OID, and not when a
column (or other node) supplies its own where clause (#11084).
"""

from unittest.mock import MagicMock

from pgadmin.browser.utils import PGChildNodeView
from pgadmin.utils.route import BaseTestGenerator

RULE_BRANCH = 'FROM pg_catalog.pg_rewrite WHERE ev_class='


class ColumnDependenciesQueryTestCase(BaseTestGenerator):
    """Render the dependencies query with and without a where clause."""

    scenarios = [
        ('Column dependencies skip the rewrite-rule branch (PostgreSQL)',
         dict(server_type='pg', where='WHERE dep.objid=16384::OID '
                                      'AND dep.objsubid=2',
              expect_rule_branch=False)),
        ('Column dependencies skip the rewrite-rule branch (EPAS)',
         dict(server_type='ppas', where='WHERE dep.objid=16384::OID '
                                        'AND dep.objsubid=2',
              expect_rule_branch=False)),
        ('Relation dependencies keep the rewrite-rule branch (PostgreSQL)',
         dict(server_type='pg', where=None, expect_rule_branch=True)),
        ('Relation dependencies keep the rewrite-rule branch (EPAS)',
         dict(server_type='ppas', where=None, expect_rule_branch=True)),
    ]

    def setUp(self):
        pass

    def runTest(self):
        conn = MagicMock()
        conn.manager.server_type = self.server_type
        conn.manager.version = 180000
        # The role dependencies query quotes the database name; with no
        # underlying psycopg connection psycopg uses its default encoding.
        conn.conn = None
        conn.db = 'postgres'
        conn.execute_dict.return_value = (True, {'rows': []})

        with self.app.app_context():
            PGChildNodeView(cmd='dependency').get_dependencies(
                conn, 2, where=self.where)

        # The first query run is the dependencies query.
        query = conn.execute_dict.call_args_list[0][0][0]
        self.assertEqual(RULE_BRANCH in query, self.expect_rule_branch)
        self.assertIn('ORDER BY refclassid, relkind', query)
