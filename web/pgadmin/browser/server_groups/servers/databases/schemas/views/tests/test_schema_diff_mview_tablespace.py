##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

from pgadmin.browser.server_groups.servers.databases.schemas.views.\
    schema_diff_view_utils import SchemaDiffViewCompare
from pgadmin.tools.schema_diff.directory_compare import \
    are_dictionaries_identical
from pgadmin.utils.route import BaseTestGenerator


class TestSchemaDiffMViewTablespace(BaseTestGenerator):
    scenarios = [
        ('{0} in the same named tablespace with different OIDs are identical'
         .format(object_type),
         dict(index=index, target_name='fast_storage', target_oid=18420,
              expected_identical=True))
        for object_type, index in [('Materialized views', False),
                                   ('Materialized view indexes', True)]
    ] + [
        ('{0} in different tablespaces with matching OIDs are different'
         .format(object_type),
         dict(index=index, target_name='slow_storage', target_oid=16420,
              expected_identical=False))
        for object_type, index in [('Materialized views', False),
                                   ('Materialized view indexes', True)]
    ]

    @staticmethod
    def _mview(index, tablespace, oid):
        properties = dict(spcname=tablespace, spcoid=oid)
        if index:
            return dict(name='mv', index={'mv_idx': properties})
        return dict(name='mv', **properties)

    def runTest(self):
        source = self._mview(self.index, 'fast_storage', 16420)
        target = self._mview(self.index, self.target_name, self.target_oid)

        with self.app.app_context():
            identical = are_dictionaries_identical(
                source, target, SchemaDiffViewCompare.keys_to_ignore, False)

        self.assertEqual(identical, self.expected_identical)
