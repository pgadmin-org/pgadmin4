##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json
import os
import unittest
from types import SimpleNamespace

from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from pgadmin.utils import server_utils, does_utility_exist
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from psycopg.conninfo import conninfo_to_dict
from unittest.mock import patch, MagicMock
from config import PG_DEFAULT_DRIVER


class IEQueryParensBalancedTest(BaseTestGenerator):
    """Test the _is_query_parens_balanced function"""

    scenarios = [
        # --- Balanced (should return True) ---
        # Parser only skips single/double-quoted strings (matching
        # psql's strtokx). Everything else is treated as literal.
        ('Balanced: empty query',
         dict(query='', expected=True)),
        ('Balanced: simple select',
         dict(query='SELECT * FROM t', expected=True)),
        ('Balanced: subquery with parens',
         dict(query='SELECT * FROM (SELECT 1) AS t', expected=True)),
        ('Balanced: nested subqueries',
         dict(query='SELECT * FROM (SELECT * FROM (SELECT 1) s) t',
              expected=True)),
        ('Balanced: parens in string literal',
         dict(query="SELECT ')' FROM t", expected=True)),
        ('Balanced: parens in double-quoted identifier',
         dict(query='SELECT "col)" FROM t', expected=True)),
        ('Balanced: function calls',
         dict(query='SELECT count(*), max(id) FROM t', expected=True)),
        ('Balanced: double-dash without paren',
         dict(query='SELECT 1 -- comment', expected=True)),
        ('Balanced: block comment without paren',
         dict(query='SELECT 1 /* comment */ FROM t', expected=True)),
        ('Balanced: dollar signs without paren',
         dict(query='SELECT $1 + $2 FROM t', expected=True)),
        ('Balanced: malicious SQL but balanced parens',
         dict(query='SELECT (1); DROP TABLE users; --',
              expected=True)),
        # --- Unbalanced / rejected (should return False) ---
        # psql's \copy parser doesn't handle --, /* */, or $tag$.
        # Parens inside these constructs ARE visible to psql.
        ('Unbalanced: paren after double-dash (psql sees it)',
         dict(query='SELECT 1 -- )\nFROM t', expected=False)),
        ('Unbalanced: double-dash newline injection',
         dict(query="SELECT 1 --\n) TO PROGRAM 'evil'",
              expected=False)),
        ('Unbalanced: paren inside block comment (psql sees it)',
         dict(query='SELECT 1 /* ) */ FROM t', expected=False)),
        ('Unbalanced: block comment RCE bypass',
         dict(query="SELECT /* ) TO PROGRAM 'id' --*/ FROM t",
              expected=False)),
        ('Unbalanced: dollar-quote RCE bypass',
         dict(query="SELECT $$ ) TO PROGRAM 'id' $$ FROM t",
              expected=False)),
        ('Unbalanced: paren in dollar-quoted string (psql sees it)',
         dict(query="SELECT $tag$)$tag$ FROM t", expected=False)),
        ('Unbalanced: TO PROGRAM injection',
         dict(query="SELECT 1) TO PROGRAM 'id' --(", expected=False)),
        ('Unbalanced: arbitrary file write injection',
         dict(query="SELECT 1) TO '/etc/cron.d/evil' --(",
              expected=False)),
        ('Unbalanced: FROM PROGRAM injection',
         dict(query="SELECT 1) FROM PROGRAM 'cmd' --(",
              expected=False)),
        ('Unbalanced: extra closing paren',
         dict(query='SELECT 1)', expected=False)),
        ('Unbalanced: single closing paren',
         dict(query=')', expected=False)),
        ('Unbalanced: closing before opening',
         dict(query=') SELECT 1 (', expected=False)),
        ('Rejected: unterminated string literal with paren',
         dict(query="SELECT ')", expected=False)),
        ('Rejected: unterminated double-quoted identifier',
         dict(query='SELECT "col)', expected=False)),
        # Whether a backslash inside a single-quoted string is an
        # escape character depends on standard_conforming_strings,
        # which the parser cannot know. Rather than guess (and risk
        # disagreeing with psql's actual parse), any backslash inside
        # a single-quoted string is rejected outright.
        ('Rejected: backslash inside single-quoted string is ambiguous',
         dict(query="SELECT E'\\')'", expected=False)),
        ('Unbalanced: E-string RCE bypass',
         dict(query="E'\\'' ) TO PROGRAM 'cmd' --'",
              expected=False)),
        ('Unbalanced: scs=off backslash escape bypass',
         dict(query="'\\'' ) TO PROGRAM 'cmd' --'",
              expected=False)),
        ('Rejected: backslash-backslash inside string is ambiguous',
         dict(query="SELECT '\\\\' FROM t", expected=False)),
        ('Unbalanced: injection split across lines',
         dict(query="SELECT 1)\nTO PROGRAM 'id' --(",
              expected=False)),
        # CVE regression: real psql (standard_conforming_strings=on,
        # the default) treats \\ as a literal character, so 'a\\'
        # closes the string literal at that second quote -- it does
        # NOT escape it. The unescaped ')' immediately after is then
        # live and closes the wrapping \\copy (...) context, exposing
        # a TO PROGRAM clause for RCE. The old parser treated \\'
        # as "still inside the string" unconditionally and missed
        # this. Reported by Arpit Jain (arpitjain099), 2026-07-27.
        ('Unbalanced: scs=on backslash-quote RCE bypass (CVE)',
         dict(query="SELECT 'a\\') TO PROGRAM 'echo pwned' x'",
              expected=False)),
        # CVE regression: the mirror image of the case above, in a
        # double-quoted identifier. strtokx applies its escape
        # character to whichever quote opened the token, so with
        # standard_conforming_strings=off the \\" in "a\\"b" is an
        # escaped quote to psql and the identifier runs on to the
        # next quote, whereas the old parser closed the identifier
        # at that quote, opened a second one, and so believed the
        # ')' was quoted. psql sees it live, closes the wrapping
        # \\copy (...) context and honours the TO PROGRAM clause,
        # which popen()s before the backend ever rejects the SQL.
        # An ordinary role can set scs=off on itself, so this needs
        # no privileged database access.
        ('Unbalanced: scs=off backslash-quote identifier bypass',
         dict(query='SELECT "a\\"b"c) TO PROGRAM \'echo pwned\' x"',
              expected=False)),
        ('Rejected: backslash inside double-quoted identifier',
         dict(query='SELECT "a\\b" FROM t', expected=False)),
        ('Balanced: doubled quote inside identifier',
         dict(query='SELECT "a""b)" FROM t', expected=True)),
    ]

    def runTest(self):
        from pgadmin.tools.import_export import _is_query_parens_balanced
        result = _is_query_parens_balanced(self.query)
        self.assertEqual(
            result, self.expected,
            "Expected {0} for query: {1}".format(self.expected, self.query)
        )


class IECreateJobInjectionTest(BaseTestGenerator):
    """Test that metacommand injection via query is blocked"""

    import_export_url = '/import_export/job/{0}'

    scenarios = [
        ('Reject TO PROGRAM injection in query export',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_inject.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query="SELECT 1) TO PROGRAM 'id' --(",
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject arbitrary file write injection in query export',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_inject.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query="SELECT 1) TO '/tmp/evil' --(",
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject FROM PROGRAM injection in query export',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_inject.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query="SELECT 1) FROM PROGRAM 'whoami' --(",
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject dollar-quote bypass injection in query export',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_inject.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query="SELECT $)$) TO PROGRAM 'id' -- $)$",
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject invalid format value',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_inject.csv',
                 format="csv); \\! id",
                 is_import=False,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 columns=[],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject invalid reject_limit value: injection',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_inject.csv',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 on_error='ignore',
                 reject_limit="5); \\! id",
                 columns=[],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject invalid reject_limit value: zero',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_inject.csv',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 on_error='ignore',
                 reject_limit=0,
                 columns=[],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject invalid reject_limit value: negative',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_inject.csv',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 on_error='ignore',
                 reject_limit='-1',
                 columns=[],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject invalid reject_limit value: boolean',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_inject.csv',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 on_error='ignore',
                 reject_limit=True,
                 columns=[],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject invalid reject_limit value: too large',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_inject.csv',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 on_error='ignore',
                 reject_limit='9223372036854775808',
                 columns=[],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject invalid reject_limit value: too many digits',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_inject.csv',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 on_error='ignore',
                 reject_limit='9' * 5000,
                 columns=[],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
        # Windows still builds a \\copy command, which psql splits by the
        # client encoding; see _has_non_ascii_text().
        ('Reject a non-ASCII query on Windows in server mode',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_inject.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query="SELECT '\u4e2d' AS a",
             ),
             is_win=True,
             server_mode=True,
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject a non-ASCII column name on Windows in server mode',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_inject.csv',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
                 columns=['c\u00f6l'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             is_win=True,
             server_mode=True,
             url=import_export_url,
             expected_status_code=400,
         )),
        # A malicious server can push the same client-encoding trick to
        # code execution on the user's own machine in desktop mode too,
        # not only on a shared pgAdmin host, so the refusal must not be
        # limited to server mode.
        ('Reject a non-ASCII query on Windows in desktop mode',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_inject.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query="SELECT '\u4e2d' AS a",
             ),
             is_win=True,
             server_mode=False,
             url=import_export_url,
             expected_status_code=400,
         )),
        # A non-ASCII filename only breaks the \copy command rather than
        # running code, but psql still parses it under the same
        # client-encoding ambiguity, so it is refused too.
        ('Reject a non-ASCII filename on Windows in server mode',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_\u00e9xport.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query="SELECT 1 AS a",
             ),
             is_win=True,
             server_mode=True,
             url=import_export_url,
             expected_status_code=400,
         )),
        ('Reject semicolon-only query in query export',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_semi_only.csv',
                 format='csv',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query=' ; \n ; ',
             ),
             url=import_export_url,
             expected_status_code=400,
         )),
    ]

    def setUp(self):
        if 'default_binary_paths' not in self.server or \
            self.server['default_binary_paths'] is None or \
            self.server['type'] not in self.server['default_binary_paths'] or \
                self.server['default_binary_paths'][self.server['type']] == '':
            self.skipTest(
                "default_binary_paths is not set for the server {0}".format(
                    self.server['name']
                )
            )

        bin_p = self.server['default_binary_paths'][self.server['type']]

        binary_path = os.path.join(bin_p, 'psql')

        if os.name == 'nt':
            binary_path = binary_path + '.exe'

        ret_val = does_utility_exist(binary_path)
        if ret_val is not None:
            self.skipTest(ret_val)

    # These scenarios use made-up file names, so run without the server
    # mode symbolic link protection (see test_import_export_symlink_race).
    @patch('pgadmin.misc.file_manager._refuses_leaf_symlinks',
           return_value=False)
    @patch('pgadmin.tools.import_export.Server')
    @patch('pgadmin.tools.import_export.filename_with_file_manager_path')
    @patch('pgadmin.tools.import_export.BatchProcess')
    @patch('pgadmin.utils.driver.{0}.server_manager.ServerManager.'
           'export_password_env'.format(PG_DEFAULT_DRIVER))
    def runTest(self, export_password_env_mock, batch_process_mock,
                filename_mock, server_mock, gate_mock):
        class TestMockServer():
            def __init__(self, name, host, port, id, username,
                         maintenance_db):
                self.name = name
                self.host = host
                self.port = port
                self.id = id
                self.username = username
                self.maintenance_db = maintenance_db

        self.server_id = parent_node_dict["server"][-1]["server_id"]
        mock_obj = TestMockServer(self.class_params['name'],
                                  self.class_params['host'],
                                  self.class_params['port'],
                                  self.server_id,
                                  self.class_params['username'],
                                  self.class_params['database']
                                  )
        mock_result = server_mock.query.filter_by.return_value
        mock_result.first.return_value = mock_obj

        filename_mock.return_value = self.params['filename']
        export_password_env_mock.return_value = True

        server_response = server_utils.connect_server(self, self.server_id)
        if server_response["info"] == "Server connected.":
            db_owner = server_response['data']['user']['name']
            self.data = database_utils.get_db_data(db_owner)

        url = self.url.format(self.server_id)

        import config
        import pgadmin.tools.import_export as ie
        # Patch only this module's own reference to config, not the real
        # global object: the module reads just config.SERVER_MODE, and
        # patching the real object would also flip SERVER_MODE for the
        # connection manager used by this same request, which needs a
        # crypt key that isn't set up in this test and fails with 503
        # before the view ever reaches its own SERVER_MODE check.
        fake_config = SimpleNamespace(
            SERVER_MODE=getattr(self, 'server_mode', config.SERVER_MODE))
        with patch.object(ie, 'IS_WIN', getattr(self, 'is_win', ie.IS_WIN)), \
                patch.object(ie, 'config', fake_config):
            response = self.tester.post(url,
                                        data=json.dumps(self.params),
                                        content_type='html/json')
        self.assertEqual(response.status_code, self.expected_status_code)

        # BatchProcess should NOT have been called for injection attempts
        self.assertFalse(batch_process_mock.called)


class IECreateJobTest(BaseTestGenerator):
    """Test the IECreateJob class"""

    import_export_url = '/import_export/job/{0}'

    scenarios = [
        ('When export file with default options',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file.csv',
                 format='csv',
                 is_import=False,
                 delimiter="",
                 quote="\"",
                 escape="'",
                 database='postgres',
                 columns=['test_col_1', 'test_col_2'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
                 schema="export_test_schema",
                 table="export_test_table"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                'export_test_schema', 'export_test_table',
                                'WITH', 'FORMAT csv', 'QUOTE \\\'"\\\'',
                                'ESCAPE \\\'\\\'\\\'\\\''],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             # Passed as a connection string so a service file's dbname
             # cannot override it.
             expected_dbname='dbname=postgres',
             expected_exit_code=[0, None]
         )),
        ('When export file with csv file, header, delimiter=tab, '
         'encoding=LATIN1',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_01',
                 format="csv",
                 encoding="LATIN1",
                 header=True,
                 delimiter="[tab]",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 database='postgres',
                 columns=['test_col_010', 'test_col_011'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
                 schema="test_schema_01",
                 table="export_test_table_01"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'test_schema_01',
                                'export_test_table_01', 'WITH',
                                'FORMAT csv', 'HEADER',
                                'ENCODING \\\'LATIN1\\\'',
                                'DELIMITER E\\\'\\\\t\\\''],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file with csv file with force_quote_column as '
         'selected cols',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_02',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 database='postgres',
                 columns=['test_col_010', 'test_col_011'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=['test_col_010'],
                 schema="test_schema_01",
                 table="export_test_table_01"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'test_schema_01',
                                'export_test_table_01', 'WITH', 'FORMAT csv',
                                'FORCE_QUOTE (test_col_010)'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file with csv file with force_quote_column *',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_03',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 database='postgres',
                 columns=['test_col_010', 'test_col_011'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=['test_col_010', 'test_col_011'],
                 total_columns=2,
                 schema="test_schema_01",
                 table="export_test_table_01"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'test_schema_01',
                                'export_test_table_01', 'WITH', 'FORMAT csv',
                                'FORCE_QUOTE *'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file with binary file, oid, encoding=UTF8',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_04',
                 format="binary",
                 encoding="UTF8",
                 oid=True,
                 delimiter="",
                 quote="\"",
                 escape="'",
                 is_import=False,
                 database='postgres',
                 columns=['test_col_020', 'test_col_021'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
                 schema="test_schema_02",
                 table="export_test_table_02"
             ),
             server_max_version=119999,
             skip_msg="OIDs not supported by EPAS/PG 12.0 and above.",
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'test_schema_02',
                                'export_test_table_02', 'UTF8',
                                'OIDS'],
             not_expected_cmd_opts=[],
             expected_exit_code=[0, None]
         )),
        ('When export file with binary file, encoding=UTF8',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_05',
                 format="binary",
                 encoding="UTF8",
                 header=True,
                 delimiter="",
                 quote="\"",
                 escape="'",
                 is_import=False,
                 database='postgres',
                 columns=['test_col_020', 'test_col_021'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=['test_col_020', 'test_col_021'],
                 schema="test_schema_02",
                 table="export_test_table_02"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'test_schema_02',
                                'export_test_table_02', 'WITH',
                                'FORMAT binary', 'ENCODING \'UTF8\''],
             not_expected_cmd_opts=['FORMAT csv', 'FORMAT text', 'HEADER',
                                    'DELIMITER', 'QUOTE', 'ESCAPE',
                                    'FORCE_QUOTE_COLUMNS', 'NULL',
                                    'DEFAULT', 'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file with text file, delimiter=|, encoding=ISO_8859_6',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_06',
                 format="text",
                 encoding="ISO_8859_6",
                 delimiter="|",
                 quote="\"",
                 escape="'",
                 null_string='abcd',
                 is_import=False,
                 database='postgres',
                 columns=['test_col_030', 'test_col_031'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=['test_col_030', 'test_col_031'],
                 schema="test_schema_03",
                 table="export_test_table_03"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'test_schema_03',
                                'export_test_table_03', 'WITH',
                                'FORMAT text', 'DELIMITER \'|\'',
                                'ENCODING \'ISO_8859_6\'', 'NULL \'abcd\''],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT csv',
                                    'HEADER', 'QUOTE', 'ESCAPE',
                                    'FORCE_QUOTE_COLUMNS', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file with binary file, delimiter=tab, '
         'encoding=ISO_8859_6',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_07',
                 format="binary",
                 encoding="ISO_8859_6",
                 quote="\"",
                 escape="'",
                 is_import=False,
                 database='postgres',
                 columns=['test_col_040', 'test_col_041'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
                 schema="test_schema_04",
                 table="export_test_table_04"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'test_schema_04',
                                'export_test_table_04', 'WITH',
                                'FORMAT binary', 'ENCODING \'ISO_8859_6\''],
             not_expected_cmd_opts=['FORMAT csv', 'FORMAT text', 'HEADER',
                                    'DELIMITER', 'QUOTE', 'ESCAPE', 'NULL',
                                    'FORCE_QUOTE_COLUMNS', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When import file with default options',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file.csv',
                 format='csv',
                 is_import=True,
                 delimiter="",
                 quote="\"",
                 escape="'",
                 database='postgres',
                 columns=['test_col_1', 'test_col_2'],
                 not_null_columns=[],
                 null_columns=[],
                 schema="export_test_schema",
                 table="export_test_table"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'FROM', 'WITH',
                                'export_test_schema', 'export_test_table',
                                'WITH', 'FORMAT csv', 'QUOTE \\\'"\\\'',
                                'ESCAPE \\\'\\\'\\\'\\\''],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text',
                                    'FORCE_QUOTE_COLUMNS'],
             expected_exit_code=[0, None]
         )),
        ('When import file with csv file, header, delimiter=tab, '
         'encoding=LATIN1',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_01',
                 format="csv",
                 encoding="LATIN1",
                 header=True,
                 delimiter="[tab]",
                 quote="'",
                 escape="\"",
                 is_import=True,
                 database='postgres',
                 columns=['test_col_010', 'test_col_011'],
                 not_null_columns=[],
                 null_columns=[],
                 schema="test_schema_01",
                 table="export_test_table_01"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'FROM', 'test_schema_01',
                                'export_test_table_01', 'WITH',
                                'FORMAT csv', 'HEADER',
                                'ENCODING \\\'LATIN1\\\'',
                                'DELIMITER E\\\'\\\\t\\\''],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text',
                                    'FORCE_QUOTE_COLUMNS'],
             expected_exit_code=[0, None]
         )),
        ('When import file with csv file with force_not_null_column and'
         ' force_null as selected cols',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_02',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=True,
                 database='postgres',
                 columns=['test_col_010', 'test_col_011'],
                 not_null_columns=['test_col_010'],
                 null_columns=['test_col_011'],
                 schema="test_schema_01",
                 table="export_test_table_01"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'FROM', 'test_schema_01',
                                'export_test_table_01', 'WITH',
                                'FORCE_NOT_NULL (test_col_010)',
                                'FORCE_NULL (test_col_011)'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text',
                                    'FORCE_QUOTE_COLUMNS'],
             expected_exit_code=[0, None]
         )),
        ('When import file with csv file with force_not_null_column and'
         ' force_null as *',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_03',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=True,
                 database='postgres',
                 columns=['test_col_010', 'test_col_011'],
                 not_null_columns=['test_col_010', 'test_col_011'],
                 null_columns=['test_col_010', 'test_col_011'],
                 total_columns=2,
                 schema="test_schema_01",
                 table="export_test_table_01"
             ),
             server_min_version=170000,
             skip_msg="FORCE_NOT_NULL * and FORCE_NULL * syntax is available "
                      "from PG/EPAS 17 and above.",
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'FROM', 'test_schema_01',
                                'export_test_table_01', 'WITH',
                                'FORCE_NOT_NULL *', 'FORCE_NULL *'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text',
                                    'FORCE_QUOTE_COLUMNS'],
             expected_exit_code=[0, None]
         )),
        ('When import file with binary file, encoding=UTF8',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_05',
                 format="binary",
                 encoding="UTF8",
                 header=True,
                 delimiter="",
                 quote="\"",
                 escape="'",
                 is_import=True,
                 database='postgres',
                 columns=['test_col_020', 'test_col_021'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=['test_col_020', 'test_col_021'],
                 schema="test_schema_02",
                 table="export_test_table_02"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'FROM', 'test_schema_02',
                                'export_test_table_02', 'WITH',
                                'FORMAT binary', 'ENCODING \'UTF8\''],
             not_expected_cmd_opts=['FORMAT csv', 'FORMAT text',
                                    'FORCE_QUOTE_COLUMNS'],
             expected_exit_code=[0, None]
         )),
        ('When import file with text file, delimiter=|, encoding=ISO_8859_6',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_06',
                 format="text",
                 encoding="ISO_8859_6",
                 delimiter="|",
                 quote="\"",
                 escape="'",
                 null_string='abcd',
                 is_import=True,
                 database='postgres',
                 columns=['test_col_030', 'test_col_031'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=['test_col_030', 'test_col_031'],
                 schema="test_schema_03",
                 table="export_test_table_03"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'FROM', 'test_schema_03',
                                'export_test_table_03', 'WITH',
                                'FORMAT text', 'DELIMITER \'|\'',
                                'ENCODING \'ISO_8859_6\'', 'NULL \'abcd\''],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT csv',
                                    'FORCE_QUOTE_COLUMNS'],
             expected_exit_code=[0, None]
         )),
        ('When import file with binary file, delimiter=tab, '
         'encoding=ISO_8859_6',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_07',
                 format="binary",
                 encoding="ISO_8859_6",
                 quote="\"",
                 escape="'",
                 is_import=True,
                 database='postgres',
                 columns=['test_col_040', 'test_col_041'],
                 not_null_columns=[],
                 null_columns=[],
                 schema="test_schema_04",
                 table="export_test_table_04"
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'FROM', 'test_schema_04',
                                'export_test_table_04', 'WITH',
                                'FORMAT binary', 'ENCODING \'ISO_8859_6\''],
             not_expected_cmd_opts=['FORMAT csv', 'FORMAT text',
                                    'FORCE_QUOTE_COLUMNS'],
             expected_exit_code=[0, None]
         )),
        ('When export file with csv using Query',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_01',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='select * from export_test_table',
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                '(select * from export_test_table\\n)'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file using Query with csv file, header, delimiter=tab, '
         'encoding=LATIN1',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_02',
                 format="csv",
                 encoding="LATIN1",
                 header=True,
                 delimiter="[tab]",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='select * from export_test_table',
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                'FORMAT csv', 'HEADER',
                                'ENCODING \\\'LATIN1\\\'',
                                'DELIMITER E\\\'\\\\t\\\'',
                                '(select * from export_test_table\\n)'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file using Query with csv file with force_quote_column '
         'as selected cols',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_03',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='select * from export_test_table',
                 force_quote_columns=['test_col_010'],

             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                'FORMAT csv', 'FORCE_QUOTE (test_col_010)',
                                '(select * from export_test_table\\n)'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file using Query with csv file with '
         'force_quote_column *',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_03',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='select * from export_test_table',
                 force_quote_columns=['*', 'test_col_011'],
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                'FORMAT csv', 'FORCE_QUOTE *',
                                '(select * from export_test_table\\n)'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file with csv using query',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_01',
                 format="csv",
                 encoding="",
                 header=False,
                 delimiter="'",
                 quote="'",
                 escape="\"",
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='select * from export_test_table',
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                '(select * from export_test_table\\n)'],
             not_expected_cmd_opts=['FORMAT binary', 'FORMAT text', 'DEFAULT',
                                    'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        ('When export file with binary using query, encoding=UTF8',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_05',
                 format="binary",
                 encoding="UTF8",
                 header=True,
                 delimiter="",
                 quote="\"",
                 escape="'",
                 is_import=False,
                 database='postgres',
                 is_query_export=True,
                 query='select * from export_test_table_02',
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                'FORMAT binary', 'ENCODING \'UTF8\'',
                                '(select * from export_test_table_02\\n)'],
             not_expected_cmd_opts=['FORMAT csv', 'FORMAT text', 'HEADER',
                                    'DELIMITER', 'QUOTE', 'ESCAPE',
                                    'FORCE_QUOTE_COLUMNS', 'NULL',
                                    'DEFAULT', 'FORCE_NOT_NULL', 'FORCE_NULL'],
             expected_exit_code=[0, None]
         )),
        # psql must never parse a query or name containing non-ASCII text:
        # under a multibyte client encoding it could read the closing quote
        # as part of a character and run TO PROGRAM.
        ('When export using a query with non-ASCII text',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_06',
                 format='csv',
                 is_import=False,
                 database='postgres',
                 is_query_export=True,
                 query="SELECT '\u4e2d' AS a, 'x) TO PROGRAM 'echo pwned' --'",
             ),
             url=import_export_url,
             expected_cmd_opts=['--quiet', '--output', '--command',
                                "COPY (SELECT '\u4e2d' AS a, 'x) TO PROGRAM",
                                'TO STDOUT WITH'],
             not_expected_cmd_opts=['\\copy'],
             expected_exit_code=[0, None]
         )),
        ('When import file into a table with non-ASCII names',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_import_file_09',
                 format='csv',
                 is_import=True,
                 database='postgres',
                 schema='sch\u00e9ma',
                 table='t\u4e2d',
                 columns=['c\u00f6l'],
                 not_null_columns=[],
                 null_columns=[],
                 force_quote_columns=[],
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY',
                                'c\u00f6l', 'FROM STDIN WITH'],
             not_expected_cmd_opts=['\\copy', '--output',
                                    'test_import_file_09'],
             expected_exit_code=[0, None]
         )),
        # psql treats an --output name starting with '|' as a command to
        # pipe to rather than a file to open; a relative name must never
        # reach it that way (see output_args() in create_import_export_job).
        ('When exporting to a filename starting with a pipe character',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='|touch /tmp/pwned',
                 format='csv',
                 is_import=False,
                 database='postgres',
                 is_query_export=True,
                 query='select 1 as a',
             ),
             url=import_export_url,
             # The product prefixes the platform's own separator
             # ('.\\' on Windows), and the command is checked as the repr
             # of its argument list, so repr() the expected name too.
             expected_cmd_opts=[
                 "--output', {0!r}".format(
                     os.path.join('.', '|touch /tmp/pwned'))],
             not_expected_cmd_opts=["--output', '|touch /tmp/pwned'"],
             expected_exit_code=[0, None]
         )),
        ('When exporting using a query ending with a semicolon',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_semi_01',
                 format='csv',
                 encoding='',
                 header=False,
                 delimiter=',',
                 quote='"',
                 escape='"',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='SELECT player, points FROM results '
                       'WHERE points > 20;',
             ),
             url=import_export_url,
             expected_cmd_opts=[
                 '--command', 'COPY', 'TO', 'WITH',
                 '(SELECT player, points FROM results WHERE points > 20'
                 '\\n)'],
             not_expected_cmd_opts=[';)'],
             expected_exit_code=[0, None]
         )),
        ('When exporting using a query ending with semicolons and whitespace',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_semi_02',
                 format='csv',
                 encoding='',
                 header=False,
                 delimiter=',',
                 quote='"',
                 escape='"',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='SELECT 1; ; \n',
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                '(SELECT 1\\n)'],
             not_expected_cmd_opts=[';)'],
             expected_exit_code=[0, None]
         )),
        ('When exporting using a query with a semicolon inside a line comment',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_semi_comment',
                 format='csv',
                 encoding='',
                 header=False,
                 delimiter=',',
                 quote='"',
                 escape='"',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='SELECT 1 -- comment;\n',
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                '(SELECT 1 -- comment;\\n\\n)'],
             not_expected_cmd_opts=['-- comment)'],
             expected_exit_code=[0, None]
         )),
        ('When exporting using a query that ends in a line comment',
         dict(
             class_params=dict(
                 sid=1,
                 name='test_export_server',
                 port=5444,
                 host='localhost',
                 database='postgres',
                 bfile='test_export',
                 username='postgres'
             ),
             params=dict(
                 filename='test_export_file_query_comment',
                 format='csv',
                 encoding='',
                 header=False,
                 delimiter=',',
                 quote='"',
                 escape='"',
                 is_import=False,
                 is_query_export=True,
                 database='postgres',
                 query='SELECT 1 -- comment',
             ),
             url=import_export_url,
             expected_cmd_opts=['--command', 'COPY', 'TO', 'WITH',
                                '(SELECT 1 -- comment\\n)'],
             not_expected_cmd_opts=['-- comment)'],
             expected_exit_code=[0, None]
         )),
    ]

    def setUp(self):

        if 'default_binary_paths' not in self.server or \
            self.server['default_binary_paths'] is None or \
            self.server['type'] not in self.server['default_binary_paths'] or \
                self.server['default_binary_paths'][self.server['type']] == '':
            self.skipTest(
                "default_binary_paths is not set for the server {0}".format(
                    self.server['name']
                )
            )

        bin_p = self.server['default_binary_paths'][self.server['type']]

        binary_path = os.path.join(bin_p, 'psql')

        if os.name == 'nt':
            binary_path = binary_path + '.exe'

        ret_val = does_utility_exist(binary_path)
        if ret_val is not None:
            self.skipTest(ret_val)

    # These scenarios use made-up file names, so run without the server
    # mode symbolic link protection (see test_import_export_symlink_race).
    # The commands expected are those built everywhere but Windows, and
    # the file an import reads is not opened.
    @patch('pgadmin.tools.import_export._open_stdin_file',
           side_effect=lambda path: os.open(os.devnull, os.O_RDONLY))
    @patch('pgadmin.tools.import_export.IS_WIN', False)
    @patch('pgadmin.misc.file_manager._refuses_leaf_symlinks',
           return_value=False)
    @patch('pgadmin.tools.import_export.Server')
    @patch('pgadmin.tools.import_export.IEMessage')
    @patch('pgadmin.tools.import_export.filename_with_file_manager_path')
    @patch('pgadmin.tools.import_export.BatchProcess')
    @patch('pgadmin.utils.driver.{0}.server_manager.ServerManager.'
           'export_password_env'.format(PG_DEFAULT_DRIVER))
    def runTest(self, export_password_env_mock, batch_process_mock,
                filename_mock, ie_message_mock, server_mock,
                gate_mock, open_stdin_mock):
        class TestMockServer():
            def __init__(self, name, host, port, id, username,
                         maintenance_db):
                self.name = name
                self.host = host
                self.port = port
                self.id = id
                self.username = username
                self.maintenance_db = maintenance_db

        self.server_id = parent_node_dict["server"][-1]["server_id"]
        mock_obj = TestMockServer(self.class_params['name'],
                                  self.class_params['host'],
                                  self.class_params['port'],
                                  self.server_id,
                                  self.class_params['username'],
                                  self.class_params['database']
                                  )
        mock_result = server_mock.query.filter_by.return_value
        mock_result.first.return_value = mock_obj

        filename_mock.return_value = self.params['filename']

        batch_process_mock.return_value.id = 140391
        batch_process_mock.return_value.set_env_variables = MagicMock(
            return_value=True
        )
        batch_process_mock.return_value.start = MagicMock(
            return_value=True
        )

        ie_message_mock.message = 'test'
        batch_process_mock.return_value.desc = ie_message_mock
        export_password_env_mock.return_value = True

        server_response = server_utils.connect_server(self, self.server_id)
        if server_response["info"] == "Server connected.":
            db_owner = server_response['data']['user']['name']
            self.data = database_utils.get_db_data(db_owner)

            resp_server_version = server_response["data"]["version"]
            if ((hasattr(self, 'server_max_version') and
                 resp_server_version > self.server_max_version) or
                (hasattr(self, 'server_min_version') and
                 resp_server_version < self.server_min_version)):
                self.skipTest(self.skip_msg)

        url = self.url.format(self.server_id)

        # Create the import/export job
        response = self.tester.post(url,
                                    data=json.dumps(self.params),
                                    content_type='html/json')
        self.assertEqual(response.status_code, 200)

        self.assertTrue(ie_message_mock.called)
        self.assertTrue(batch_process_mock.called)

        if self.expected_cmd_opts:
            for opt in self.expected_cmd_opts:
                arg = repr(batch_process_mock.call_args_list[0][1]['args'])
                self.assertIn(
                    opt,
                    arg
                )
        if self.not_expected_cmd_opts:
            for opt in self.not_expected_cmd_opts:
                arg = repr(batch_process_mock.call_args_list[0][1]['args'])
                self.assertNotIn(
                    opt,
                    arg
                )
        if getattr(self, 'expected_dbname', None):
            args = batch_process_mock.call_args_list[0][1]['args']
            self.assertIn('--dbname', args)
            # In server mode the client credential files follow the
            # database in the string; see utility_conninfo().
            self.assertEqual(
                {k: v for k, v in conninfo_to_dict(
                    args[args.index('--dbname') + 1]).items()
                 if k not in ('passfile', 'sslcert', 'sslkey')},
                conninfo_to_dict(self.expected_dbname))


class IECreateJobDatabaseRequiredTest(BaseTestGenerator):
    """An import or export without a target database must be rejected up
    front, before any job is created, rather than letting libpq pick one."""

    import_export_url = '/import_export/job/{0}'

    scenarios = [
        ('When export with an empty database name',
         dict(
             params=dict(
                 filename='test_export_file.csv',
                 format='csv',
                 is_import=False,
                 schema='public',
                 table='test_table',
                 database=''
             ),
             url=import_export_url
         )),
        ('When import with a null database name',
         dict(
             params=dict(
                 filename='test_import_file.csv',
                 format='csv',
                 is_import=True,
                 schema='public',
                 table='test_table',
                 database=None
             ),
             url=import_export_url
         )),
        ('When export without a database name',
         dict(
             params=dict(
                 filename='test_export_file.csv',
                 format='csv',
                 is_import=False,
                 schema='public',
                 table='test_table'
             ),
             url=import_export_url
         )),
    ]

    @patch('pgadmin.tools.import_export.BatchProcess')
    def runTest(self, batch_process_mock):
        self.server_id = parent_node_dict["server"][-1]["server_id"]
        url = self.url.format(self.server_id)

        response = self.tester.post(url,
                                    data=json.dumps(self.params),
                                    content_type='html/json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(json.loads(response.data)['errormsg'],
                         'Database parameter is required.')
        self.assertFalse(batch_process_mock.called)


class IEUnsafeNonAsciiFilenameTestCase(unittest.TestCase):
    """_has_unsafe_non_ascii_filename() checks the whole filename in
    server mode (a hostile server could shape the path), but only near a
    closing quote in desktop mode (the path is the user's own choice, so
    a non-ASCII folder name used normally -- far from any quote -- must
    not be refused needlessly)."""

    def test_ascii_filename_is_never_unsafe(self):
        self._check(SERVER_MODE=True, filename='export.csv', unsafe=False)
        self._check(SERVER_MODE=False, filename='export.csv', unsafe=False)

    def test_server_mode_refuses_any_non_ascii_byte(self):
        self._check(SERVER_MODE=True,
                    filename='C:\\Users\\J\u00fcrgen\\export.csv',
                    unsafe=True)

    def test_desktop_mode_allows_a_non_ascii_folder_far_from_a_quote(self):
        self._check(SERVER_MODE=False,
                    filename='C:\\Users\\J\u00fcrgen\\export.csv',
                    unsafe=False)

    def test_desktop_mode_refuses_non_ascii_next_to_a_quote(self):
        self._check(SERVER_MODE=False, filename="export\u00e9'.csv",
                    unsafe=True)

    def _check(self, SERVER_MODE, filename, unsafe):
        import pgadmin.tools.import_export as ie
        with patch.object(ie, 'config', SimpleNamespace(
                SERVER_MODE=SERVER_MODE)):
            self.assertEqual(
                ie._has_unsafe_non_ascii_filename(filename), unsafe)


class IEStripTrailingSemicolonsTest(BaseTestGenerator):
    """Test the strip_trailing_semicolons function"""

    scenarios = [
        ('No semicolon',
         dict(query='SELECT 1', expected='SELECT 1')),
        ('Single trailing semicolon',
         dict(query='SELECT 1;', expected='SELECT 1')),
        ('Trailing semicolon followed by whitespace and newline',
         dict(query='SELECT 1;  \r\n', expected='SELECT 1')),
        ('Multiple trailing semicolons with spaces',
         dict(query='SELECT 1; ; \n', expected='SELECT 1')),
        ('Semicolon inside single-quoted string is untouched',
         dict(query="SELECT ';'", expected="SELECT ';'")),
        ('Internal semicolon in multi-statement is preserved',
         dict(query='SELECT 1; SELECT 2;', expected='SELECT 1; SELECT 2')),
        ('Newline before trailing semicolon is preserved for -- comments',
         dict(query='SELECT 1 -- c\n;', expected='SELECT 1 -- c\n')),
        ('Trailing newline without semicolon is preserved',
         dict(query='SELECT 1 -- c\n', expected='SELECT 1 -- c\n')),
        ('Semicolon inside line comment retains terminating newline',
         dict(query='SELECT 1 -- comment;\n',
              expected='SELECT 1 -- comment;\n')),
        ('Semicolon inside block comment is untouched',
         dict(query='SELECT 1 /* ; /* ; */ */',
              expected='SELECT 1 /* ; /* ; */ */')),
        ('Semicolon inside dollar-quoted string is untouched',
         dict(query='SELECT $q$;$q$', expected='SELECT $q$;$q$')),
        ('Only semicolons and trailing whitespace',
         dict(query=';\n ; ', expected='')),
        ('Line comment after a trailing semicolon is removed',
         dict(query='SELECT 1; -- c;\n', expected='SELECT 1')),
        ('Block comment after a trailing semicolon is removed',
         dict(query='SELECT 1;\n/* c; */', expected='SELECT 1')),
        ('Comment between statements is preserved',
         dict(query='SELECT 1; -- c\nSELECT 2;',
              expected='SELECT 1; -- c\nSELECT 2')),
        ('Backslash in a standard string is an ordinary character',
         dict(query="SELECT '\\', '; --';", expected="SELECT '\\', '; --'")),
        ('Dollar signs in an identifier do not start a dollar quote',
         dict(query="SELECT 1 AS a$b$, '$b$; --'",
              expected="SELECT 1 AS a$b$, '$b$; --'")),
        ('Backslash in an escape string escapes the quote',
         dict(query="SELECT E'\\'; --';", expected="SELECT E'\\'; --'")),
        ('Leading whitespace before semicolons is preserved',
         dict(query=' ; \n ; ', expected=' ')),
    ]

    def runTest(self):
        from pgadmin.utils.sql_text import strip_trailing_semicolons
        self.assertEqual(
            strip_trailing_semicolons(self.query), self.expected)


class IEJsonExportUnitTest(BaseTestGenerator):
    """Test JSON export validation and PG 19+ cmd.sql rendering."""

    import_export_url = '/import_export/job/{0}'

    scenarios = [
        ('JSON export on PG 19 without FORCE_ARRAY',
         dict(
             version=190000,
             params=dict(
                 filename='export.json',
                 format='json',
                 is_import=False,
                 force_array=False,
                 delimiter=',',
                 null_string='NULL',
                 header=True,
                 quote='"',
                 escape="'",
                 encoding='UTF8',
                 database='postgres',
                 schema='public',
                 table='test_table',
                 columns=['id', 'name'],
                 force_quote_columns=['id'],
             ),
             expected_status=200,
             expected_cmd_opts=['COPY', 'TO', 'STDOUT', 'FORMAT json',
                                "ENCODING 'UTF8'"],
             not_expected_cmd_opts=['FORCE_ARRAY', 'DELIMITER', 'NULL',
                                    'HEADER', 'QUOTE', 'ESCAPE',
                                    'FORCE_QUOTE'],
         )),
        ('JSON export on PG 19 with FORCE_ARRAY',
         dict(
             version=190000,
             params=dict(
                 filename='export.json',
                 format='json',
                 is_import=False,
                 force_array=True,
                 delimiter=',',
                 null_string='NULL',
                 database='postgres',
                 schema='public',
                 table='test_table',
                 columns=[],
             ),
             expected_status=200,
             expected_cmd_opts=['COPY', 'TO', 'STDOUT', 'FORMAT json',
                                'FORCE_ARRAY'],
             not_expected_cmd_opts=['DELIMITER', 'NULL'],
         )),
        ('JSON query export on PG 19 with FORCE_ARRAY',
         dict(
             version=190000,
             params=dict(
                 filename='query_export.json',
                 format='json',
                 is_import=False,
                 is_query_export=True,
                 query='SELECT id, name FROM test_table',
                 force_array=True,
                 delimiter=',',
                 null_string='NULL',
                 database='postgres',
             ),
             expected_status=200,
             expected_cmd_opts=['COPY', '(SELECT id, name FROM test_table\n)',
                                'TO', 'STDOUT', 'FORMAT json', 'FORCE_ARRAY'],
             not_expected_cmd_opts=['DELIMITER', 'NULL'],
         )),
        ('CSV export on PG 19 ignores force_array',
         dict(
             version=190000,
             params=dict(
                 filename='export.csv',
                 format='csv',
                 is_import=False,
                 force_array=True,
                 delimiter=',',
                 database='postgres',
                 schema='public',
                 table='test_table',
             ),
             expected_status=200,
             expected_cmd_opts=['FORMAT csv', "DELIMITER ','"],
             not_expected_cmd_opts=['FORCE_ARRAY', 'FORMAT json'],
         )),
        ('JSON import on PG 19 is rejected',
         dict(
             version=190000,
             params=dict(
                 filename='import.json',
                 format='json',
                 is_import=True,
                 database='postgres',
                 schema='public',
                 table='test_table',
             ),
             expected_status=400,
             expected_err='JSON format is only supported for export '
                          'operations.',
         )),
        ('JSON export on PG 18 is rejected',
         dict(
             version=180000,
             params=dict(
                 filename='export.json',
                 format='json',
                 is_import=False,
                 database='postgres',
                 schema='public',
                 table='test_table',
             ),
             expected_status=400,
             expected_err='JSON format is only supported for PostgreSQL 19 '
                          'and above.',
         )),
    ]

    @patch('pgadmin.tools.import_export.IS_WIN', False)
    @patch('pgadmin.tools.import_export.BatchProcess')
    @patch('pgadmin.tools.import_export.does_utility_exist', return_value=None)
    @patch('pgadmin.tools.import_export.filename_with_file_manager_path')
    @patch('pgadmin.tools.import_export.open_utility_file_or_error',
           return_value=('test_file.json', None, None))
    @patch('pgadmin.tools.import_export._save_import_export_settings')
    @patch('pgadmin.utils.driver.get_driver')
    def runTest(self, get_driver_mock, _save_mock, _open_mock,
                filename_mock, _util_mock, batch_process_mock):
        filename_mock.return_value = self.params['filename']

        conn_mock = MagicMock()
        conn_mock.connected.return_value = True
        manager_mock = MagicMock()
        manager_mock.version = self.version
        manager_mock.utility.return_value = '/usr/bin/psql'
        manager_mock.connection.return_value = conn_mock
        manager_mock.use_ssh_tunnel = False
        manager_mock.user = 'postgres'
        conn_mock.manager = manager_mock

        def qt_ident(_c, *args):
            return '.'.join(f'"{a}"' for a in args if a)

        def qt_literal(v, _c=None):
            return "'" + str(v).replace("'", "''") + "'"

        driver_mock = MagicMock()
        driver_mock.connection_manager.return_value = manager_mock
        driver_mock.qtIdent.side_effect = qt_ident
        get_driver_mock.return_value = driver_mock

        batch_inst = MagicMock()
        batch_inst.id = 1
        batch_inst.desc.message = 'job'
        batch_process_mock.return_value = batch_inst

        self.server_id = parent_node_dict["server"][-1]["server_id"]
        url = self.import_export_url.format(self.server_id)
        with patch.dict(self.app.jinja_env.filters, {
            'qtIdent': qt_ident,
            'qtLiteral': qt_literal,
        }):
            response = self.tester.post(url,
                                        data=json.dumps(self.params),
                                        content_type='html/json')

        self.assertEqual(response.status_code, self.expected_status)
        if self.expected_status != 200:
            self.assertEqual(json.loads(response.data)['errormsg'],
                             self.expected_err)
            self.assertFalse(batch_process_mock.called)
            return

        self.assertTrue(batch_process_mock.called)
        args = batch_process_mock.call_args_list[0][1]['args']
        cmd_str = args[args.index('--command') + 1]
        for opt in getattr(self, 'expected_cmd_opts', []):
            self.assertIn(opt, cmd_str)
        for opt in getattr(self, 'not_expected_cmd_opts', []):
            self.assertNotIn(opt, cmd_str)
