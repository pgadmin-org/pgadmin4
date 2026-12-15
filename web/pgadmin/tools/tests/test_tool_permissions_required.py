##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""RBAC regression: tool backend routes must enforce the tool permission.

pgAdmin gates each tool behind a permission (tools_query_tool,
tools_grant_wizard, tools_schema_diff, tools_erd_tool, tools_psql_tool,
tools_debugger, ...). Historically the @permissions_required decorator was
applied only to a single 'front door' route per tool, while alternate
initialisation routes, object-discovery/SQL/apply routes and Socket.IO
handlers relied on @pga_login_required alone. That let a user who had been
denied a tool still drive the rest of that tool's backend workflow:

  * View/Edit Data via sqleditor.initialize_viewdata (Query Tool),
  * object discovery, SQL preview and the real GRANT via the grant wizard,
  * schema diff initialisation, enumeration and comparison,
  * ERD initialisation and DDL generation,
  * the PSQL panel,
  * the debugger's stored-argument routes.

This test logs in as a user with no roles (therefore no tool permissions)
and asserts that every one of those backend routes returns HTTP 403, i.e.
the permission gate fires before the route body runs. It is deliberately a
single consolidated 'blanket' check so that a newly-added route in any of
these blueprints which forgets the decorator is caught here.

Also covers three further front-door-only gaps found auditing the same
pattern beyond the original CVE fix's scope:

  * AI Reports (tools_ai): the Security/Performance/Design report routes
    in the llm blueprint had no server-side permission check at all --
    only the frontend menu was hidden behind AllPermissionTypes.TOOLS_AI
    (see llm/static/js/ai_tools.js). A denied user could call any of the
    14 report/report-stream routes directly and have real server/
    database/schema content sent to the configured external LLM
    provider.
  * import_export_servers: only 'save' was gated; 'get_servers' and
    'load_servers' relied on @pga_login_required alone.
  * search_objects: only 'search' was gated; 'types' was not.

The permission check is the outermost decorator, so it runs before any
connection/transaction lookup; dummy path parameters (ids of 1, a random
trans_id) are sufficient to reach and trip it.

Skipped in DESKTOP mode, where every request is auto-authenticated as the
all-permissions DESKTOP_USER and no permission decorator is exercisable.
"""

import secrets
import sqlite3
import uuid

import config
import flask

from pgadmin.tools.user_management.PgAdminPermissions import \
    AllPermissionTypes
from pgadmin.utils.route import BaseTestGenerator
from regression.test_setup import config_data
from regression.python_test_utils.test_utils import \
    create_user_wise_test_client, create_user, login_using_user_account

test_user_details = None
if config.SERVER_MODE:
    test_user_details = config_data['pgAdmin4_test_non_admin_credentials']


# A throwaway transaction id; these routes never get far enough to use it.
_TRANS = secrets.choice(range(1, 9999999))


class ToolPermissionRequiredTestCase(BaseTestGenerator):
    """A user lacking a tool's permission must get 403 from every backend
    route in that tool, not just its primary entry point."""

    scenarios = [
        # --- Query Tool: View/Edit Data alternate init (AC-001) ---
        ('sqleditor.initialize_viewdata requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.initialize_viewdata',
              url_kwargs=dict(trans_id=_TRANS, cmd_type=1, obj_type='table',
                              sgid=1, sid=1, did=1, obj_id=1))),
        # The filter dialog runs the caller's WHERE clause before any
        # transaction exists, and the routes below run SQL on a transaction
        # id, which must stop working once the permission is removed.
        ('sqleditor.filter_validate requires tools_query_tool',
         dict(method='put', endpoint='sqleditor.filter_validate',
              url_kwargs=dict(sid=1, did=1, obj_id=1))),
        # set_filter_data updates (and runs) the data-sort/filter WHERE
        # text on an existing View Data transaction; it must stop working
        # once the Query Tool permission is removed.
        ('sqleditor.set_filter_data requires tools_query_tool',
         dict(method='put', endpoint='sqleditor.set_filter_data',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.view_data_start requires tools_query_tool',
         dict(method='get', endpoint='sqleditor.view_data_start',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.query_tool_start requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.query_tool_start',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.query_tool_download requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.query_tool_download',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.save requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.save',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.nlq_chat_stream requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.nlq_chat_stream',
              url_kwargs=dict(trans_id=_TRANS))),
        # The result-reading and helper routes also run on a transaction
        # and must be gated too (they were not in the first pass).
        ('sqleditor.poll requires tools_query_tool',
         dict(method='get', endpoint='sqleditor.poll',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.fetch_window requires tools_query_tool',
         dict(method='get', endpoint='sqleditor.fetch_window',
              url_kwargs=dict(trans_id=_TRANS, from_rownum=0, to_rownum=0))),
        ('sqleditor.fetch_all_from_start requires tools_query_tool',
         dict(method='get', endpoint='sqleditor.fetch_all_from_start',
              url_kwargs=dict(trans_id=_TRANS, limit=1))),
        ('sqleditor.autocomplete requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.autocomplete',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.download_binary_data requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.download_binary_data',
              url_kwargs=dict(trans_id=_TRANS))),
        ('sqleditor.explain_analyze_stream requires tools_query_tool',
         dict(method='post', endpoint='sqleditor.explain_analyze_stream',
              url_kwargs=dict(trans_id=_TRANS))),

        # --- Grant Wizard: discovery, SQL preview, apply (AC-002) ---
        ('grant_wizard.objects requires tools_grant_wizard',
         dict(method='get', endpoint='grant_wizard.objects',
              url_kwargs=dict(sid=1, did=1, node_id=1, node_type='table'))),
        ('grant_wizard.modified_sql requires tools_grant_wizard',
         dict(method='post', endpoint='grant_wizard.modified_sql',
              url_kwargs=dict(sid=1, did=1))),
        ('grant_wizard.apply requires tools_grant_wizard',
         dict(method='post', endpoint='grant_wizard.apply',
              url_kwargs=dict(sid=1, did=1))),

        # --- Schema Diff: init, enumeration, connect, ddl (AC-005) ---
        ('schema_diff.initialize requires tools_schema_diff',
         dict(method='get', endpoint='schema_diff.initialize',
              url_kwargs=dict(trans_id=_TRANS))),
        ('schema_diff.servers requires tools_schema_diff',
         dict(method='get', endpoint='schema_diff.servers',
              url_kwargs=dict())),
        ('schema_diff.get_server requires tools_schema_diff',
         dict(method='get', endpoint='schema_diff.get_server',
              url_kwargs=dict(sid=1, did=1))),
        ('schema_diff.connect_server requires tools_schema_diff',
         dict(method='post', endpoint='schema_diff.connect_server',
              url_kwargs=dict(sid=1))),
        ('schema_diff.connect_database requires tools_schema_diff',
         dict(method='post', endpoint='schema_diff.connect_database',
              url_kwargs=dict(sid=1, did=1))),
        ('schema_diff.databases requires tools_schema_diff',
         dict(method='get', endpoint='schema_diff.databases',
              url_kwargs=dict(sid=1))),
        ('schema_diff.schemas requires tools_schema_diff',
         dict(method='get', endpoint='schema_diff.schemas',
              url_kwargs=dict(sid=1, did=1))),
        ('schema_diff.ddl_compare requires tools_schema_diff',
         dict(method='get', endpoint='schema_diff.ddl_compare',
              url_kwargs=dict(trans_id=_TRANS, source_sid=1, source_did=1,
                              source_scid=1, target_sid=1, target_did=1,
                              target_scid=1, source_oid=1, target_oid=1,
                              node_type='table', comp_status='Different'))),

        # --- ERD: init and DDL generation (audit, new) ---
        ('erd.initialize requires tools_erd_tool',
         dict(method='post', endpoint='erd.initialize',
              url_kwargs=dict(trans_id=_TRANS, sgid=1, sid=1, did=1))),
        ('erd.prequisite requires tools_erd_tool',
         dict(method='get', endpoint='erd.prequisite',
              url_kwargs=dict(trans_id=_TRANS, sgid=1, sid=1, did=1))),
        ('erd.sql requires tools_erd_tool',
         dict(method='post', endpoint='erd.sql',
              url_kwargs=dict(trans_id=_TRANS, sgid=1, sid=1, did=1))),

        # --- PSQL: panel (audit, new) ---
        ('psql.panel requires tools_psql_tool',
         dict(method='post', endpoint='psql.panel',
              url_kwargs=dict(trans_id=_TRANS))),

        # --- Debugger: directly-addressable stored-argument routes ---
        ('debugger.get_arguments requires tools_debugger',
         dict(method='get', endpoint='debugger.get_arguments',
              url_kwargs=dict(sid=1, did=1, scid=1, func_id=1))),
        ('debugger.set_arguments requires tools_debugger',
         dict(method='post', endpoint='debugger.set_arguments',
              url_kwargs=dict(sid=1, did=1, scid=1, func_id=1))),
        ('debugger.clear_arguments requires tools_debugger',
         dict(method='post', endpoint='debugger.clear_arguments',
              url_kwargs=dict(sid=1, did=1, scid=1, func_id=1))),

        # --- AI Reports: Security/Performance/Design, all levels ---
        ('llm.security_report requires tools_ai',
         dict(method='get', endpoint='llm.security_report',
              url_kwargs=dict(sid=1))),
        ('llm.security_report_stream requires tools_ai',
         dict(method='get', endpoint='llm.security_report_stream',
              url_kwargs=dict(sid=1))),
        ('llm.database_security_report requires tools_ai',
         dict(method='get', endpoint='llm.database_security_report',
              url_kwargs=dict(sid=1, did=1))),
        ('llm.database_security_report_stream requires tools_ai',
         dict(method='get',
              endpoint='llm.database_security_report_stream',
              url_kwargs=dict(sid=1, did=1))),
        ('llm.schema_security_report requires tools_ai',
         dict(method='get', endpoint='llm.schema_security_report',
              url_kwargs=dict(sid=1, did=1, scid=1))),
        ('llm.schema_security_report_stream requires tools_ai',
         dict(method='get', endpoint='llm.schema_security_report_stream',
              url_kwargs=dict(sid=1, did=1, scid=1))),
        ('llm.performance_report requires tools_ai',
         dict(method='get', endpoint='llm.performance_report',
              url_kwargs=dict(sid=1))),
        ('llm.performance_report_stream requires tools_ai',
         dict(method='get', endpoint='llm.performance_report_stream',
              url_kwargs=dict(sid=1))),
        ('llm.database_performance_report requires tools_ai',
         dict(method='get', endpoint='llm.database_performance_report',
              url_kwargs=dict(sid=1, did=1))),
        ('llm.database_performance_report_stream requires tools_ai',
         dict(method='get',
              endpoint='llm.database_performance_report_stream',
              url_kwargs=dict(sid=1, did=1))),
        ('llm.database_design_report requires tools_ai',
         dict(method='get', endpoint='llm.database_design_report',
              url_kwargs=dict(sid=1, did=1))),
        ('llm.database_design_report_stream requires tools_ai',
         dict(method='get', endpoint='llm.database_design_report_stream',
              url_kwargs=dict(sid=1, did=1))),
        ('llm.schema_design_report requires tools_ai',
         dict(method='get', endpoint='llm.schema_design_report',
              url_kwargs=dict(sid=1, did=1, scid=1))),
        ('llm.schema_design_report_stream requires tools_ai',
         dict(method='get', endpoint='llm.schema_design_report_stream',
              url_kwargs=dict(sid=1, did=1, scid=1))),

        # --- Import/Export Servers: front-door-only gap ---
        ('import_export_servers.get_servers requires '
         'tools_import_export_servers',
         dict(method='get', endpoint='import_export_servers.get_servers',
              url_kwargs=dict())),
        ('import_export_servers.load_servers requires '
         'tools_import_export_servers',
         dict(method='post', endpoint='import_export_servers.load_servers',
              url_kwargs=dict())),

        # --- Search Objects: front-door-only gap ---
        ('search_objects.types requires tools_search_objects',
         dict(method='get', endpoint='search_objects.types',
              url_kwargs=dict(sid=1, did=1))),
    ]

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest(
                'Tool permission decorators are only exercisable in SERVER '
                'mode; DESKTOP mode auto-authenticates as the '
                'all-permissions DESKTOP_USER on every request.'
            )

    @create_user_wise_test_client(test_user_details)
    def runTest(self):
        # Build the URL through the URL map so we exercise the registered
        # route exactly and don't hard-code blueprint prefixes.
        with self.app.test_request_context():
            url = flask.url_for(self.endpoint, **self.url_kwargs)

        http = getattr(self.tester, self.method)
        response = http(url, follow_redirects=False)

        self.assertEqual(
            response.status_code, 403,
            'Route {0} ({1} {2}) did not enforce its tool permission for a '
            'user lacking it: expected 403, got {3}. Body: {4!r}'.format(
                self.endpoint, self.method.upper(), url,
                response.status_code, response.data[:200]
            )
        )


def _grant_role(user_id, permissions):
    """Give ``user_id`` a single role carrying exactly ``permissions``.

    Mirrors create_user()'s direct-SQLite approach (the config DB has no
    live connection during these API tests). The role is deliberately not
    'Administrator', which would bypass every gate, so the user carries
    only the listed tool permissions.
    """
    conn = sqlite3.connect(config.TEST_SQLITE_PATH)
    try:
        cur = conn.cursor()
        role_name = 'perm_test_role_' + uuid.uuid4().hex[:8]
        cur.execute(
            'INSERT INTO role (name, description, permissions) '
            'VALUES (?,?,?)',
            (role_name, 'role carrying specific tool permissions for the '
             'nlq two-permission test', ','.join(permissions)))
        role_id = cur.lastrowid
        cur.execute(
            'INSERT INTO roles_users (user_id, role_id) VALUES (?,?)',
            (user_id, role_id))
        conn.commit()
    finally:
        conn.close()


class QueryToolAIRoutesRequireBothPermissionsTestCase(BaseTestGenerator):
    """The AI routes of the Query Tool are gated by BOTH tools_query_tool
    AND tools_ai: nlq_chat_stream (the natural language query chat) and
    explain_analyze_stream (the AI analysis of an EXPLAIN plan). Both send
    the user's SQL or plan to the configured LLM provider.

    The blanket test above only proves a user with *no* permissions is
    blocked, which cannot tell the two requirements apart. For each route
    this asserts that:

      * a user who HAS tools_query_tool but NOT tools_ai still gets 403,
        so the added tools_ai requirement actually bites;
      * a route gated on tools_query_tool alone (poll) is NOT 403 for the
        same user, so that 403 is specifically due to the missing AI
        permission and not a missing Query Tool permission; and
      * a user who has BOTH permissions is not refused by the gate, so the
        requirement is not stricter than intended.
    """

    scenarios = [
        ('nlq needs tools_ai on top of tools_query_tool',
         dict(endpoint='sqleditor.nlq_chat_stream')),
        ('explain_analyze_stream needs tools_ai on top of tools_query_tool',
         dict(endpoint='sqleditor.explain_analyze_stream')),
    ]

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest(
                'Tool permission decorators are only exercisable in SERVER '
                'mode; DESKTOP mode auto-authenticates as the '
                'all-permissions DESKTOP_USER on every request.'
            )

    def _client_with(self, permissions):
        """A logged-in test client for a new user that carries exactly
        ``permissions`` (and no other role)."""
        user_details = {
            'login_username': 'qtool_ai_perm_{0}@example.com'.format(
                uuid.uuid4().hex[:8]),
            'login_password': 'adminedb',
        }
        user_id = create_user(user_details)
        _grant_role(user_id, permissions)

        client = self.app.test_client()
        client.setApp(self.app)
        client.test_config_data = {
            'login_username': user_details['login_username'],
            'login_password': user_details['login_password'],
        }
        login_using_user_account(client)
        return client

    def runTest(self):
        main_tester = self.__class__.tester
        try:
            with self.app.test_request_context():
                ai_url = flask.url_for(self.endpoint, trans_id=_TRANS)
                poll_url = flask.url_for(
                    'sqleditor.poll', trans_id=_TRANS)

            # Query Tool only -- deliberately not the AI permission.
            client = self._client_with([AllPermissionTypes.tools_query_tool])

            # The AI route additionally requires tools_ai -> forbidden.
            ai_resp = client.post(ai_url, follow_redirects=False)
            self.assertEqual(
                ai_resp.status_code, 403,
                '{0} must stay 403 for a user that has tools_query_tool '
                'but not tools_ai; got {1}. Body: {2!r}'.format(
                    self.endpoint, ai_resp.status_code, ai_resp.data[:200]))

            # Control: a tools_query_tool-only route must pass the gate for
            # the same user (any non-403 status), proving the grant works
            # and the 403 above is caused by the missing AI permission.
            poll_resp = client.get(poll_url, follow_redirects=False)
            self.assertNotEqual(
                poll_resp.status_code, 403,
                'poll is gated on tools_query_tool alone and must NOT be '
                '403 for a user that has it; got 403, so the Query Tool '
                'grant did not take effect and the assertion above is '
                'inconclusive.')

            # Both permissions -> not refused by the permission gate. The
            # request goes on to fail later (there is no such session), so
            # only the status of the gate is asserted.
            both = self._client_with([AllPermissionTypes.tools_query_tool,
                                      AllPermissionTypes.tools_ai])
            both_resp = both.post(ai_url, follow_redirects=False)
            self.assertNotEqual(
                both_resp.status_code, 403,
                '{0} must not be refused for a user that has both '
                'tools_query_tool and tools_ai; got 403. Body: {1!r}'
                .format(self.endpoint, both_resp.data[:200]))
        finally:
            self.__class__.tester = main_tester

    def tearDown(self):
        pass
