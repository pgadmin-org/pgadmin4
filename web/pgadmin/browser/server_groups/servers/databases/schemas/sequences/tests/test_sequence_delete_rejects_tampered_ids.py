##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""End-to-end guard for the multi-delete id hardening (CWE-89).

The sequence node stands in for all the nodes whose multi-delete route was
hardened to coerce the request-supplied object ids to integers via
PGChildNodeView.validate_object_ids(). They share the identical call site,
so one live route test, together with the unit test
(test_validate_object_ids) and the wiring guard
(test_multi_delete_validates_ids), covers the set.

This sends a non-integer id in the delete body and asserts the route
answers 400 Bad Request *before* running any SQL -- i.e. the smuggled
value never reaches the delete template. No sequence needs to exist: the
id is rejected ahead of the object lookup, so the only live dependency is
a connected database (which check_precondition requires).
"""

import json

from pgadmin.browser.server_groups.servers.databases.schemas.tests import \
    utils as schema_utils
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils


class SequenceDeleteRejectsTamperedIdsTestCase(BaseTestGenerator):
    """A multi-delete request carrying a non-integer object id must be
    rejected with 400 before any SQL runs."""

    url = '/browser/sequence/obj/'

    # Stacked-statement and non-numeric payloads that must never reach SQL.
    scenarios = [
        ('Stacked-statement id is rejected',
         dict(ids=['1; DROP TABLE x; --'])),
        ('Non-numeric id is rejected', dict(ids=['abc'])),
        ('Mixed good/bad id list is rejected whole',
         dict(ids=[1, '2); SELECT pg_sleep(5)'])),
    ]

    def setUp(self):
        super().setUp()
        self.db_name = parent_node_dict["database"][-1]["db_name"]
        schema_info = parent_node_dict["schema"][-1]
        self.server_id = schema_info["server_id"]
        self.db_id = schema_info["db_id"]
        db_con = database_utils.connect_database(self, utils.SERVER_GROUP,
                                                 self.server_id, self.db_id)
        if not db_con['data']["connected"]:
            raise Exception("Could not connect to database.")
        self.schema_id = schema_info["schema_id"]
        self.schema_name = schema_info["schema_name"]
        schema_response = schema_utils.verify_schemas(self.server,
                                                      self.db_name,
                                                      self.schema_name)
        if not schema_response:
            raise Exception("Could not find the schema.")

    def runTest(self):
        response = self.tester.delete(
            self.url + str(utils.SERVER_GROUP) + '/' +
            str(self.server_id) + '/' +
            str(self.db_id) + '/' +
            str(self.schema_id) + '/',
            follow_redirects=False,
            data=json.dumps({'ids': self.ids}),
            content_type='html/json'
        )

        self.assertEqual(
            response.status_code, 400,
            'A non-integer object id must be rejected with 400 before any '
            'SQL runs; got {0}. Body: {1!r}'.format(
                response.status_code, response.data[:200]))

        # Confirm it is our identifier-validation rejection, not some other
        # 400, and that the payload is not echoed back into SQL.
        body = response.data.decode('utf-8', 'replace').lower()
        self.assertIn('identifier', body)

    def tearDown(self):
        database_utils.disconnect_database(self, self.server_id, self.db_id)
