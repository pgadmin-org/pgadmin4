##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Every result set returned by a script with several statements can be shown,
rather than only that of the last statement."""

import asyncio
import json
import pickle
import re
import secrets
import threading
import time
from unittest.mock import MagicMock, patch

from psycopg import pq

from config import PG_DEFAULT_DRIVER
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.tools.sqleditor.tests.execute_query_test_utils \
    import poll_for_query_results
from pgadmin.tools.sqleditor.utils import query_tool_preferences as qtp
from pgadmin.utils.driver import get_driver
from pgadmin.utils.driver.psycopg3.server_manager import CONN_STRING
from pgadmin.utils.preferences import Preferences
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

MAX_SETS = 'pgadmin.tools.sqleditor.utils.start_running_query.' \
           'get_max_result_sets'
EDITABLE = 'pgadmin.tools.sqleditor.are_multi_result_sets_editable'


class MultiResultSetsTest(BaseTestGenerator):
    scenarios = [
        ('Every result is described', dict(check='check_summary')),
        ('A command that comes last does not hide the result sets',
         dict(check='check_command_last')),
        ('A result set without rows is kept', dict(check='check_no_rows')),
        ('RETURNING, CALL, EXPLAIN and SHOW return result sets',
         dict(check='check_other_result_sets')),
        ('An empty script has no result set',
         dict(check='check_empty_script')),
        ('Any result set can be opened', dict(check='check_open')),
        ('A repeated column name is made unique in each result set',
         dict(check='check_duplicate_columns')),
        ('Pages are read from the requested result set',
         dict(check='check_pages')),
        ('All the rows can be read from the requested result set',
         dict(check='check_fetch_all')),
        ('Every result set is kept by default',
         dict(check='check_no_limit')),
        ('Only the most recent result sets are kept, commands not counted',
         dict(check='check_limit')),
        ('The results of an earlier script are gone',
         dict(check='check_stale')),
        ('The results of an earlier script are gone if the next one fails',
         dict(check='check_stale_after_error')),
        ('Incomplete or invalid parameters are refused',
         dict(check='check_invalid_parameters')),
        ('A result set is downloaded without running the script again',
         dict(check='check_download')),
        ('A download is not affected by other requests',
         dict(check='check_download_while_paging')),
        ('Binary data is read from the requested result set',
         dict(check='check_binary')),
        ('A cell that does not exist is reported',
         dict(check='check_binary_out_of_range')),
        ('A lost connection is not reported as a missing result set',
         dict(check='check_connection_lost')),
        ('Results are kept after COMMIT', dict(
            check='check_transaction_end', sql_end='COMMIT;')),
        ('Results are kept after ROLLBACK', dict(
            check='check_transaction_end', sql_end='ROLLBACK;')),
        ('Several result sets are read-only, even after an editable one',
         dict(check='check_read_only')),
        ('A result set followed by a command is read-only',
         dict(check='check_read_only_command_last')),
        ('A single result set that comes last is editable',
         dict(check='check_editable')),
        ('Each result set is limited to the first rows',
         dict(check='check_row_limit')),
        ('Each result set is limited without support in libpq',
         dict(check='check_row_limit', chunked=False)),
        ('Pages and rows are read up to the row limit',
         dict(check='check_row_limit_pages')),
        ('Pages and rows are read up to the row limit without support in '
         'libpq', dict(check='check_row_limit_pages', chunked=False)),
        ('Downloads end at the row limit',
         dict(check='check_row_limit_download')),
        ('Downloads end at the row limit without support in libpq',
         dict(check='check_row_limit_download', chunked=False)),
        ('Statements run in full although the rows returned are limited',
         dict(check='check_row_limit_returning')),
        ('Without the row limit all the rows are returned again',
         dict(check='check_row_limit_removed')),
        ('The row limit does not leave unread rows on the connection',
         dict(check='check_row_limit_memory')),
        ('An error after some rows is reported with a row limit',
         dict(check='check_row_limit_error')),
        ('COPY fails in the same way with a row limit',
         dict(check='check_row_limit_copy')),
        ('A result is only editable if it has all of its rows',
         dict(check='check_row_limit_editable')),
        ('The row limit applies when the preference is off',
         dict(check='check_row_limit_preference_off')),
        ('The row limit does not apply to a server cursor',
         dict(check='check_row_limit_server_cursor')),
        ('The row limit is kept when the tab is initialised again',
         dict(check='check_row_limit_reinitialise')),
        ('A row limit that is not valid is refused',
         dict(check='check_row_limit_invalid')),
        ('EXPLAIN gives a plan for each statement and changes nothing',
         dict(check='check_explain')),
        ('EXPLAIN changes nothing in a transaction that is open',
         dict(check='check_explain_in_transaction')),
        ('EXPLAIN does not run functions that change data',
         dict(check='check_explain_function')),
        ('EXPLAIN runs nothing if a script is not split as it should be',
         dict(check='check_explain_wrong_split')),
        ('EXPLAIN skips statements that have no plan',
         dict(check='check_explain_skipped')),
        ('EXPLAIN of just COMMIT or ROLLBACK is not taken for the toolbar',
         dict(check='check_explain_end_transaction')),
        ('EXPLAIN allows parameters without values',
         dict(check='check_explain_generic_plan')),
        ('EXPLAIN ANALYZE runs every statement',
         dict(check='check_explain_analyze')),
        ('EXPLAIN ANALYZE undoes the script if a statement fails',
         dict(check='check_explain_analyze_error')),
        ('EXPLAIN ANALYZE follows the transactions of the script',
         dict(check='check_explain_analyze_transaction')),
        ('EXPLAIN ANALYZE refuses to chain a transaction that is not open',
         dict(check='check_explain_analyze_chain')),
        ('EXPLAIN ANALYZE leaves the transaction open without auto-commit',
         dict(check='check_explain_analyze_no_auto_commit')),
        ('EXPLAIN ANALYZE runs a single statement without a transaction',
         dict(check='check_explain_analyze_single')),
        ('EXPLAIN tells where an error is',
         dict(check='check_explain_error')),
        ('EXPLAIN ANALYZE stops when it is cancelled',
         dict(check='check_explain_cancel')),
        ('EXPLAIN ANALYZE stops when it is cancelled between statements',
         dict(check='check_explain_cancel_between')),
        ('EXPLAIN of a long script does not use up the TCP ports',
         dict(check='check_explain_event_loops')),
        ('The row limit does not apply to plans',
         dict(check='check_explain_row_limit')),
        ('EXPLAIN of a single statement works as before',
         dict(check='check_explain_single')),
        ('EXPLAIN reports a lost connection',
         dict(check='check_explain_connection_lost')),
        ('Each result set is saved to its own table',
         dict(check='check_edit')),
        ('A result set followed by a command is editable',
         dict(check='check_edit_command_last')),
        ('Rows are added to the table of their result set',
         dict(check='check_edit_add')),
        ('Deleting all the rows only affects one result set',
         dict(check='check_edit_delete_all')),
        ('Deleting all the rows after other changes were saved',
         dict(check='check_edit_delete_all_after_changes')),
        ('Deleting all the rows after the result set was loaded again',
         dict(check='check_edit_delete_all_after_reload')),
        ('Deleting all the rows finds those that have another key',
         dict(check='check_edit_delete_all_other_keys')),
        ('Deleting all the rows finds those that were added',
         dict(check='check_edit_delete_all_added')),
        ('Delete All finds rows inserted into an empty result',
         dict(check='check_edit_delete_all_empty')),
        ('Deleting all the rows finds one with a key set by a trigger',
         dict(check='check_edit_delete_all_trigger')),
        ('Result sets that have no key or are of no table are read-only',
         dict(check='check_edit_not_updatable')),
        ('The columns of each result set are told apart',
         dict(check='check_edit_columns')),
        ('A change to a row that is gone is refused',
         dict(check='check_edit_row_gone')),
        ('A change to a table that was replaced is refused',
         dict(check='check_edit_table_replaced')),
        ('Result sets are read-only if the preference is off',
         dict(check='check_edit_preference_off')),
        ('A single result set can be saved with or without its ids',
         dict(check='check_edit_single')),
        ('A result set that was cut off is read-only',
         dict(check='check_edit_truncated')),
        ('Changes to a result set of an earlier script are refused',
         dict(check='check_edit_stale')),
        ('Changes with incomplete ids are refused',
         dict(check='check_edit_invalid_parameters')),
        ('Changes are refused if the connection was lost',
         dict(check='check_edit_connection_lost')),
        ('Result sets are read-only after COMMIT', dict(
            check='check_edit_transaction_end', sql_end='COMMIT;')),
        ('Result sets are read-only after ROLLBACK', dict(
            check='check_edit_transaction_end', sql_end='ROLLBACK;')),
        ('Result sets before a ROLLBACK in the script are read-only', dict(
            check='check_edit_script_boundary', sql_end='ROLLBACK')),
        ('Result sets before a COMMIT in the script are read-only', dict(
            check='check_edit_script_boundary', sql_end='COMMIT')),
        ('Result sets before END in the script are read-only', dict(
            check='check_edit_script_boundary', sql_end='END')),
        ('Result sets before a ROLLBACK TO in the script are read-only', dict(
            check='check_edit_script_boundary',
            sql_end='ROLLBACK TO SAVEPOINT s; RELEASE SAVEPOINT s')),
        ('Changes are part of the transaction that is open',
         dict(check='check_edit_in_transaction')),
        ('Only the last result is returned when the preference is off',
         dict(check='check_preference_off')),
        ('Only the last result is returned with a server cursor',
         dict(check='check_server_cursor')),
        ('The result sets can be read at the same time',
         dict(check='check_concurrent_reads')),
        ('Results are freed when the connection is released',
         dict(check='check_released')),
        ('Results are freed when the connection is reset',
         dict(check='check_reset')),
        ('The preferences set the number of result sets to keep',
         dict(check='check_preferences')),
    ]

    def setUp(self):
        database_info = parent_node_dict["database"][-1]
        self.db_name = database_info["db_name"]
        self.server_id = database_info["server_id"]
        self.db_id = database_info["db_id"]
        db_con = database_utils.connect_database(
            self, utils.SERVER_GROUP, self.server_id, self.db_id)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to the database.")
        self.trans_id = str(secrets.choice(range(1, 9999999)))
        self.table = 'multi_results_' + secrets.token_hex(4)
        self._initialise()
        if not getattr(self, 'chunked', True):
            # As when libpq is older than 17.
            self._patch(
                'pgadmin.utils.driver.psycopg3.cursor.AsyncDictCursor.'
                '_set_chunked_rows_mode', return_value=False)
        # Whatever the preferences are, start with every result set kept.
        self.max_sets = self._patch(MAX_SETS, return_value=0)
        self.editable = self._patch(EDITABLE, return_value=True)
        self._run('CREATE TABLE {0}(id int PRIMARY KEY, v text)'.format(
            self.table))

    def tearDown(self):
        self._run('ROLLBACK')
        self._run('DROP TABLE IF EXISTS {0}, {0}_b, {0}_c'.format(self.table))
        self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        database_utils.disconnect_database(self, self.server_id, self.db_id)

    def runTest(self):
        getattr(self, self.check)()

    def check_summary(self):
        data = self._run(
            "INSERT INTO {0} SELECT g, 'x' FROM generate_series(1, 5) g;"
            "SELECT * FROM {0}; UPDATE {0} SET v = 'y' WHERE id < 3;"
            "CREATE TEMP TABLE {0}_t(a int); SELECT 'last' AS a".format(
                self.table))
        self.assertEqual(data['result'], [['last']])
        self.assertEqual(data['active_result_index'], 4)
        self.assertFalse(data['result_sets_truncated'])
        self.assertEqual(data['result_sets'], [
            self._entry(0, 'INSERT 0 5', affected=5),
            self._entry(1, 'SELECT 5', rows=5),
            self._entry(2, 'UPDATE 2', affected=2),
            self._entry(3, 'CREATE TABLE'),
            self._entry(4, 'SELECT 1', rows=1),
        ])

    def check_command_last(self):
        data = self._run('SELECT 1 AS a; CREATE TEMP TABLE {0}_t()'.format(
            self.table))
        self.assertIsNone(data['colinfo'])
        self.assertEqual(data['active_result_index'], 1)
        self.assertEqual(self._open(data, 0)['result'], [[1]])

    def check_no_rows(self):
        data = self._run('SELECT 1 AS a WHERE false; SELECT 2')
        self.assertEqual(data['result_sets'][0],
                         self._entry(0, 'SELECT 0', rows=0))
        opened = self._open(data, 0)
        self.assertEqual(opened['result'], [])
        self.assertEqual([col['name'] for col in opened['colinfo']], ['a'])
        self.assertEqual(opened['rows_affected'], 0)

    def check_other_result_sets(self):
        data = self._run(
            "INSERT INTO {0} VALUES (1, 'a') RETURNING id;"
            "EXPLAIN SELECT 1; SHOW work_mem; SELECT 1".format(self.table))
        self.assertEqual([res['kind'] for res in data['result_sets']],
                         ['rows'] * 4)
        self.assertEqual(self._open(data, 0)['result'], [[1]])

    def check_empty_script(self):
        data = self._run('-- nothing')
        self.assertEqual([res['kind'] for res in data['result_sets']],
                         ['command'])

    def check_open(self):
        data = self._run("SELECT 1 AS a; SELECT 'x'::text AS b, 2 AS c;"
                         "SELECT 3 AS d")
        for index, rows, names, types in (
                (0, [[1]], ['a'], {'integer'}),
                (1, [['x', 2]], ['b', 'c'], {'text', 'integer'}),
                (2, [[3]], ['d'], {'integer'})):
            opened = self._open(data, index)
            self.assertEqual(opened['result'], rows)
            self.assertEqual([c['name'] for c in opened['colinfo']], names)
            self.assertEqual([c['pos'] for c in opened['colinfo']],
                             list(range(len(names))))
            self.assertEqual({t['typname'] for t in opened['types']}, types)
            self.assertEqual(opened['execution_id'], data['execution_id'])
            self.assertEqual(opened['result_index'], index)
            self.assertFalse(opened['can_edit'])
            self.assertIsNone(opened['primary_keys'])
            # Everything poll() returns but the list of results is there.
            self.assertEqual(
                set(data) - set(opened),
                {'result_sets', 'result_sets_truncated',
                 'active_result_index', 'explain_results'})

    def check_duplicate_columns(self):
        data = self._run('SELECT 1 AS a, 2 AS a; SELECT 3 AS a, 4 AS a')
        for index in (0, 1):
            self.assertEqual(
                [(col['name'], col['display_name'])
                 for col in self._open(data, index)['colinfo']],
                [('a', 'a'), ('a-2', 'a')])

    def check_pages(self):
        data = self._run('SELECT generate_series(1, 2500) AS a;'
                         'SELECT generate_series(1, 2500) * 10 AS a')
        opened = self._open(data, 0)
        self.assertEqual(len(opened['result']), 1000)
        self.assertEqual(opened['rows_affected'], 2500)
        self.assertEqual(opened['pagination'], {
            'page_size': 1000, 'page_count': 3, 'page_no': 1,
            'rows_from': 1, 'rows_to': 1000, 'next_page': 0})
        # What is returned for the last result has the same form.
        self.assertEqual(data['pagination'], opened['pagination'])

        for index, factor in ((0, 1), (1, 10)):
            page = self._window(data, index, 2001, 3000)
            self.assertEqual(
                page['result'], [[n * factor] for n in range(2001, 2501)])
            self.assertEqual(page['pagination'], {
                'page_size': 1000, 'page_count': 3, 'page_no': 3,
                'rows_from': 2001, 'rows_to': 2500, 'next_page': 0})
            self.assertEqual(page['row_count'], 2500)
        self.assertEqual(
            self._window(data, 0, 2501, 3000)['result'], [])

        # Without the parameters, it is still the last result.
        page = self._json(self.tester.get(
            '/sqleditor/fetch_window/{0}/2/3'.format(self.trans_id)))
        self.assertEqual(page['data']['result'], [[20], [30]])

    def check_fetch_all(self):
        data = self._run('SELECT generate_series(1, 5) AS a; SELECT 9')
        response = self.tester.get(
            '/sqleditor/fetch_all_from_start/{0}/3?{1}'.format(
                self.trans_id, self._query(data, 0)))
        self.assertEqual(self._json(response)['data']['result'],
                         [[1], [2], [3]])

    def check_no_limit(self):
        # Use the limit from the default of the preference.
        with self.app.test_request_context():
            self.max_sets.return_value = Preferences.module(
                'sqleditor').preference('max_result_sets').default
        data = self._run(';'.join(
            'SELECT {0} AS a'.format(n) for n in range(25)))
        self.assertFalse(data['result_sets_truncated'])
        self.assertEqual(data['active_result_index'], 24)
        self.assertEqual([res['available'] for res in data['result_sets']],
                         [True] * 25)
        for index in range(25):
            self.assertEqual(self._open(data, index)['result'], [[index]])

    def check_limit(self):
        self.max_sets.return_value = 3
        data = self._run(
            'SELECT 0; SELECT 1; SELECT 2; CREATE TEMP TABLE {0}_t(a int);'
            'SELECT 4; SELECT 5; DROP TABLE {0}_t'.format(self.table))
        self.assertTrue(data['result_sets_truncated'])
        self.assertEqual([res['available'] for res in data['result_sets']],
                         [False, False, True, False, True, True, False])
        for index in (2, 4, 5):
            self.assertEqual(self._open(data, index)['result'], [[index]])
        for index in (0, 1, 3, 6, 7):
            self._assert_gone(data, index)

        # Nothing is dropped if there are no more than that.
        data = self._run('SELECT 0; SELECT 1; SELECT 2')
        self.assertFalse(data['result_sets_truncated'])
        self.assertEqual(self._open(data, 0)['result'], [[0]])

    def check_stale(self):
        old = self._run('SELECT 1; SELECT 2')
        new = self._run('SELECT 3; SELECT 4')
        self.assertNotEqual(old['execution_id'], new['execution_id'])
        self._assert_gone(old, 0)
        self.assertEqual(self._open(new, 0)['result'], [[3]])

    def check_stale_after_error(self):
        old = self._run('SELECT 1; SELECT 2')
        started = self._start('SELECT 3; SELECT 1/0')
        poll = self._poll_error()
        self.assertIn('division by zero', poll['errormsg'])
        self.assertNotEqual(started['execution_id'], old['execution_id'])
        self._assert_gone(old, 0)
        self._assert_gone(started, 0)

    def check_invalid_parameters(self):
        data = self._run('SELECT 1; SELECT 2')
        for query in ('execution_id=' + data['execution_id'],
                      'result_index=0', 'execution_id=&result_index=0',
                      'execution_id={0}&result_index=x'.format(
                          data['execution_id'])):
            response = self.tester.get(
                '/sqleditor/fetch_window/{0}/1/1?{1}'.format(
                    self.trans_id, query))
            self.assertEqual(response.status_code, 400, query)
        self._assert_gone(data, -1, window_only=True)

    def check_download(self):
        # Each run adds a row, so running it again would show.
        sql = "INSERT INTO {0} SELECT count(*) + 1, 'a' FROM {0};" \
              "SELECT v AS first FROM {0}; DROP TABLE IF EXISTS {0}_t;" \
              "SELECT 'x' AS second".format(self.table)
        data = self._run(sql)
        # As sent by a client that asks for the query to be run again.
        text = self._download(data, 1, query=sql, query_commited=True)
        self.assertEqual(text.split(), ['"first"', '"a"'])
        self.assertEqual(
            json.loads(self._download(data, 3, format='json')), 'x')
        self.assertEqual(
            self._run('SELECT id FROM ' + self.table)['result'], [[1]])
        self.assertEqual(self._download(data, 1, status=410), None)

    def check_download_while_paging(self):
        data = self._run('SELECT generate_series(1, 9000) AS a; SELECT 1')
        response = self._post_download(data, 0, buffered=False)
        chunks = response.iter_encoded()
        text = next(chunks)
        self.assertEqual(self._window(data, 0, 5, 5)['result'], [[5]])
        text += next(chunks)
        # Nor by the next script, which frees the results.
        self._run('SELECT 2')
        text += b''.join(chunks)
        response.close()
        self.assertEqual([int(n) for n in text.split()[1:]],
                         list(range(1, 9001)))

    def check_binary(self):
        data = self._run(r"SELECT '\x0aff'::bytea AS a; SELECT 1")
        self.assertEqual(self._open(data, 0)['result'], [['binary data']])
        response = self._post_binary(0, 0, **self._ids(data, 0))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b'\x0a\xff')

    def check_binary_out_of_range(self):
        data = self._run(r"SELECT '\x0a'::bytea AS a; SELECT '\x0b'::bytea")
        # With the parameters, and without them for the last result.
        for params in (self._ids(data, 0), {}):
            for row, col, error in (
                    (0, 5, 'Requested cell is out of range.'),
                    (9, 0, 'Invalid row/column position.'),
                    (-1, 0, 'Invalid row/column position.')):
                response = self._post_binary(row, col, **params)
                self.assertEqual(response.status_code, 500)
                self.assertEqual(self._json(response)['errormsg'], error)

    def check_connection_lost(self):
        data = self._run('SELECT 1; SELECT 2')
        self._connection().conn.pgconn.finish()
        for response in (
                self._get_result_set(data, 0),
                self._get_window(data, 1, 1, 1),
                self.tester.get(
                    '/sqleditor/fetch_all_from_start/{0}/3?{1}'.format(
                        self.trans_id, self._query(data, 1))),
                self._post_download(data, 0),
                self._post_binary(0, 0, **self._ids(data, 0))):
            self.assertEqual(response.status_code, 503)
            self.assertEqual(self._json(response)['info'], 'CONNECTION_LOST')
        self._restart()

    def check_transaction_end(self):
        data = self._run("BEGIN; INSERT INTO {0} VALUES (1, 'a');"
                         'SELECT * FROM {0}; SELECT 2'.format(self.table))
        started = self._start(self.sql_end)
        self.assertEqual(started['execution_id'], data['execution_id'])
        ended = self._poll()
        self.assertEqual(ended['result'], self.sql_end[:-1])
        self.assertIsNone(ended['colinfo'])
        self.assertIsNone(ended['active_result_index'])
        self.assertEqual(ended['execution_id'], data['execution_id'])
        self.assertEqual(ended['result_sets'], data['result_sets'])
        self.assertEqual(self._open(data, 2)['result'], [[1, 'a']])
        self.assertEqual(self._open(data, 3)['result'], [[2]])

        self._run('SELECT 5')
        self._assert_gone(data, 2)

    def check_read_only(self):
        self._run("INSERT INTO {0} VALUES (1, 'a')".format(self.table))
        data = self._run('SELECT * FROM ' + self.table)
        self.assertEqual(list(data['primary_keys']), ['id'])

        self.editable.return_value = False
        data = self._run('SELECT 1; SELECT * FROM ' + self.table)
        self.assertIsNone(data['primary_keys'])
        self.assertFalse(data['has_oids'])
        self.assertFalse(self._command()[1].can_edit())
        self._assert_save(refused=True)

    def check_read_only_command_last(self):
        self._run("INSERT INTO {0} VALUES (1, 'a')".format(self.table))
        self._run('SELECT * FROM ' + self.table)
        data = self._run('SELECT * FROM {0}; ANALYZE {0}'.format(self.table))
        self.assertIsNone(data['primary_keys'])
        self._assert_save(refused=True)

    def check_editable(self):
        self._run("INSERT INTO {0} VALUES (1, 'a')".format(self.table))
        data = self._run("SET work_mem = '5MB'; SELECT * FROM {0}".format(
            self.table))
        self.assertEqual(list(data['primary_keys']), ['id'])
        self._assert_save(refused=False)

    def check_row_limit(self):
        self._set_limit(100)
        data = self._run(
            'SELECT generate_series(1, 250) AS a;'
            'SELECT generate_series(1, 50) AS a;'
            'SELECT 1 AS a WHERE false;'
            'INSERT INTO {0} SELECT generate_series(1, 300);'
            'SELECT generate_series(1, 100) AS a;'
            'SELECT generate_series(1, 101) AS a'.format(self.table))
        self.assertEqual(
            [(res['command_tag'], res['row_count'], res['rows_affected'],
              res['rows_truncated']) for res in data['result_sets']],
            [('SELECT 250', 100, None, True), ('SELECT 50', 50, None, False),
             ('SELECT 0', 0, None, False), ('INSERT 0 300', None, 300, False),
             ('SELECT 100', 100, None, False),
             ('SELECT 101', 100, None, True)])
        # Every result set is still there.
        self.assertFalse(data['result_sets_truncated'])

        self.assertTrue(data['rows_truncated'])
        self.assertEqual(data['rows_affected'], 100)
        self.assertEqual(data['result'], [[n] for n in range(1, 101)])
        for index, rows, truncated in (
                (0, 100, True), (1, 50, False), (2, 0, False),
                (4, 100, False), (5, 100, True)):
            opened = self._open(data, index)
            self.assertEqual(opened['result'],
                             [[n] for n in range(1, rows + 1)])
            self.assertEqual([col['name'] for col in opened['colinfo']],
                             ['a'])
            self.assertEqual(opened['rows_affected'], rows)
            self.assertIs(opened['rows_truncated'], truncated)

        # The transaction control buttons have no rows to leave out.
        self._start('COMMIT;')
        self.assertFalse(self._poll()['rows_truncated'])
        self.assertTrue(self._open(data, 0)['rows_truncated'])

    def check_row_limit_pages(self):
        self._set_limit(1500)
        data = self._run('SELECT generate_series(1, 5000) AS a;'
                         'SELECT generate_series(1, 5000) * 10 AS a')
        for index, factor in ((0, 1), (1, 10)):
            opened = self._open(data, index)
            self.assertEqual(len(opened['result']), 1000)
            self.assertEqual(opened['pagination']['page_count'], 2)
            page = self._window(data, index, 1001, 2000)
            self.assertEqual(
                page['result'], [[n * factor] for n in range(1001, 1501)])
            self.assertEqual(page['pagination']['page_count'], 2)
            self.assertEqual(page['row_count'], 1500)
            self.assertEqual(
                self._window(data, index, 1501, 2000)['result'], [])
            response = self.tester.get(
                '/sqleditor/fetch_all_from_start/{0}/9999?{1}'.format(
                    self.trans_id, self._query(data, index)))
            self.assertEqual(len(self._json(response)['data']['result']),
                             1500)

        # The same for the last result, without the parameters.
        self.assertEqual(data['pagination']['page_count'], 2)
        page = self._json(self.tester.get(
            '/sqleditor/fetch_window/{0}/1001/2000'.format(
                self.trans_id)))['data']
        self.assertEqual(page['result'],
                         [[n * 10] for n in range(1001, 1501)])
        self.assertEqual(page['pagination']['page_count'], 2)
        response = self.tester.get(
            '/sqleditor/fetch_all_from_start/{0}/9999'.format(self.trans_id))
        self.assertEqual(len(self._json(response)['data']['result']), 1500)

    def check_row_limit_download(self):
        self._set_limit(2)
        sql = "INSERT INTO {0} SELECT count(*) + 1 FROM {0};" \
              r"SELECT convert_to('r' || g, 'UTF8') AS b" \
              " FROM generate_series(1, 5) g;" \
              "SELECT generate_series(1, 5) AS a".format(self.table)
        data = self._run(sql)
        text = self._download(data, 1, query=sql, query_commited=True)
        self.assertEqual(len(text.splitlines()), 3, text)
        self.assertEqual(self._download(data, 2).split(), ['"a"', '1', '2'])
        # Without the parameters, for the last result.
        response = self.tester.post(
            '/sqleditor/query_tool/download/{0}'.format(self.trans_id),
            data=json.dumps({'query': sql, 'query_commited': True}),
            content_type='application/json')
        self.assertEqual(response.data.split(), [b'"a"', b'1', b'2'])

        response = self._post_binary(1, 0, **self._ids(data, 1))
        self.assertEqual(response.data, b'r2')
        response = self._post_binary(2, 0, **self._ids(data, 1))
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self._run('SELECT id FROM ' + self.table)['result'],
                         [[1]])

    def check_row_limit_returning(self):
        self._set_limit(3)
        data = self._run(
            'INSERT INTO {0} SELECT generate_series(1, 10) RETURNING id;'
            'SELECT count(*) FROM {0}'.format(self.table))
        self.assertEqual(self._open(data, 0)['result'], [[1], [2], [3]])
        self.assertTrue(data['result_sets'][0]['rows_truncated'])
        self.assertEqual(data['result_sets'][0]['command_tag'], 'INSERT 0 10')
        self.assertEqual([str(v) for v in data['result'][0]], ['10'])

    def check_row_limit_removed(self):
        self._set_limit(100)
        sql = 'SELECT generate_series(1, 250); SELECT generate_series(1, 250)'
        self.assertTrue(self._run(sql)['rows_truncated'])
        self._set_limit(-1)
        data = self._run(sql)
        self.assertFalse(data['rows_truncated'])
        self.assertEqual(len(data['result']), 250)
        self.assertEqual([(res['row_count'], res['rows_truncated'])
                          for res in data['result_sets']], [(250, False)] * 2)

    def check_row_limit_memory(self):
        self._set_limit(10)
        self._run('SELECT generate_series(1, 5000); SELECT 1')
        conn = self._connection()
        # The cursor may run other statements next, which have no limit.
        self.assertIsNone(conn._Connection__async_cursor._row_limit)
        result = conn._Connection__execution.results[0]
        if pq.version() < 170000:
            self.skipTest('Reading rows in chunks needs libpq 17.')
        # Only one chunk is held.
        self.assertEqual(result.pgresult.ntuples, 10)
        self.assertEqual(result.total_rows, 5000)

    def check_row_limit_error(self):
        self._set_limit(10)
        self._start('SELECT 1; SELECT 1 / (500 - g) '
                    'FROM generate_series(1, 1000) g')
        self.assertIn('division by zero', self._poll_error()['errormsg'])
        self.assertEqual(self._run('SELECT 1')['result'], [[1]])

    def check_row_limit_copy(self):
        errors = []
        for limit in (-1, 10):
            self._set_limit(limit)
            self._start('SELECT 1; COPY (SELECT 1) TO STDOUT')
            conn = self._connection()
            for _ in range(100):
                if conn._Connection__async_query_error:
                    break
                time.sleep(0.05)
            errors.append(conn._Connection__async_query_error)
            conn.conn.pgconn.finish()
            self._restart()
        self.assertTrue(errors[0])
        self.assertEqual(errors[0], errors[1])

    def check_row_limit_editable(self):
        self._run("INSERT INTO {0} SELECT g, 'a' FROM "
                  "generate_series(1, 3) g".format(self.table))
        sql = 'SELECT * FROM {0} ORDER BY id'.format(self.table)
        self.assertEqual(list(self._run(sql)['primary_keys']), ['id'])

        self._set_limit(2)
        for max_sets in (0, None):
            self.max_sets.return_value = max_sets
            data = self._run(sql)
            self.assertTrue(data['rows_truncated'])
            self.assertIsNone(data['primary_keys'])
            self.assertFalse(self._command()[1].can_edit())
        self._run('DELETE FROM {0} WHERE id > 1'.format(self.table))
        self._run('SELECT * FROM {0}, generate_series(1, 3)'.format(
            self.table))
        self._assert_save(refused=True)

        # All of the rows are there, so nothing can be missed.
        data = self._run(sql)
        self.assertFalse(data['rows_truncated'])
        self.assertEqual(list(data['primary_keys']), ['id'])
        self._assert_save(refused=False)

    def check_row_limit_preference_off(self):
        self.max_sets.return_value = None
        self._set_limit(100)
        data = self._run('SELECT 1; SELECT generate_series(1, 250)')
        self.assertEqual(data['result_sets'], [])
        self.assertEqual(len(data['result']), 100)
        self.assertTrue(data['rows_truncated'])

    def check_row_limit_server_cursor(self):
        self._set_limit(10)
        self._set_option('server_cursor', True)
        try:
            data = self._run('SELECT generate_series(1, 50) AS a')
            self.assertEqual(len(data['result']), 50)
            self.assertFalse(data['rows_truncated'])
        finally:
            self._set_option('server_cursor', False)

    def check_row_limit_reinitialise(self):
        self._set_limit(10)
        self._initialise()
        self.assertEqual(
            len(self._run('SELECT generate_series(1, 50)')['result']), 10)

        response = self.tester.post(
            '/sqleditor/initialize/sqleditor/update_connection/'
            '{0}/{1}/{2}/{3}'.format(self.trans_id, utils.SERVER_GROUP,
                                     self.server_id, self.db_id),
            data=json.dumps({
                'user': self.server['username'], 'role': None,
                'password': self.server['db_password'],
                'database_name': self.db_name}),
            content_type='html/json')
        self.trans_id = str(self._json(response)['data']['trans_id'])
        self.assertEqual(
            len(self._run('SELECT generate_series(1, 50)')['result']), 10)

    def check_row_limit_invalid(self):
        for limit in (0, -2, 2 ** 31, '10', 1.5, True, None, [10]):
            response = self._post_limit(limit)
            self.assertEqual(response.status_code, 400, limit)
        self.assertEqual(
            len(self._run('SELECT generate_series(1, 50)')['result']), 50)

    def check_explain(self):
        self._add_rows()
        data = self._explain(
            "SELECT 1;\nSELECT * FROM {0}; SELECT 3;\n\n"
            "UPDATE {0} SET v = 'y';INSERT INTO {0} VALUES (9, 'z');"
            "DELETE FROM {0}; CREATE TABLE {0}_t AS SELECT 1; "
            "WITH d AS (DELETE FROM {0} RETURNING *) SELECT * FROM d")
        self._assert_explained(data, *[('ok', 'EXPLAIN', None)] * 8)
        results = data['explain_results']
        self.assertEqual([r['statement_start_line'] for r in results],
                         [1, 2, 2, 4, 4, 4, 4, 4])
        self.assertEqual(results[1]['sql'],
                         'SELECT * FROM {0}'.format(self.table))
        self.assertEqual([r['statement_start_col'] for r in results[:4]],
                         [0, 0, 16 + len(self.table), 0])
        self.assertEqual(results[2]['statement_start'], 26 + len(self.table))
        self.assertEqual(results[3]['plan'][0]['Plan']['Operation'], 'Update')
        self.assertEqual(data['transaction_status'], 0)
        self.assertEqual(data['result_sets'], [])
        # What is returned besides is the last plan.
        self.assertEqual(json.loads(data['result'][0][0]),
                         results[-1]['plan'])
        self._assert_rows(5, "v = 'x'")
        self._assert_rows(5)
        self.assertEqual(self._run("SELECT to_regclass('{0}_t')".format(
            self.table))['result'], [[None]])

    def check_explain_in_transaction(self):
        self._set_option('auto_commit', False)
        self._add_rows()
        for _ in range(2):
            data = self._explain("DELETE FROM {0}; SELECT 1")
            self._assert_explained(data, *[('ok', 'EXPLAIN', None)] * 2)
            self.assertEqual(data['transaction_status'], 2)
        # An error does not end the transaction, and it is not read-only.
        self._explain_error('SELECT 1; SELECT nothing')
        self._add_rows(6)
        self._run('COMMIT;')
        self._assert_rows(10)
        self._run('COMMIT;')
        # None is left open where there was none.
        data = self._explain("DELETE FROM {0}; SELECT 1")
        self.assertEqual(data['transaction_status'], 0)

    def check_explain_function(self):
        self._run(
            "CREATE SEQUENCE {0}_s; CREATE FUNCTION {0}_f() RETURNS bigint "
            "IMMUTABLE LANGUAGE sql AS $$ SELECT nextval('{0}_s') $$".format(
                self.table))
        try:
            # The second time in a transaction that has run a query. Undoing
            # that to a savepoint would not reset the sequence.
            for auto_commit in (True, False):
                self._set_option('auto_commit', auto_commit)
                self._run('SELECT 1')
                error = self._explain_error('SELECT 1; SELECT {0}_f()')
                self.assertIn('read-only transaction', error['errormsg'])
                self.assertEqual(
                    self._run('SELECT is_called FROM {0}_s'.format(
                        self.table))['result'], [[False]])
        finally:
            self._run('ROLLBACK;')
            self._set_option('auto_commit', True)
            self._run('DROP FUNCTION {0}_f; DROP SEQUENCE {0}_s'.format(
                self.table))

    def check_explain_wrong_split(self):
        self._add_rows()

        def split(sql, _):
            return [{'sql': part, 'start': 0, 'start_line': 1,
                     'start_col': 0, 'words': ['SELECT']}
                    for part in ('SELECT 1', sql)]

        self._patch('pgadmin.tools.sqleditor.utils.'
                    'apply_explain_plan_wrapper.split_statements',
                    side_effect=split)
        for analyze in (False, True):
            data = self._explain_error(
                'SELECT 1; COMMIT; DELETE FROM {0}', analyze)
            self.assertIn('multiple commands', data['errormsg'])
        self._assert_rows(5)

    def check_explain_skipped(self):
        self._add_rows()
        for sql in ('DROP TABLE {0}',
                    'TRUNCATE {0}; DO $$ BEGIN DELETE FROM {0}; END $$;'
                    'EXPLAIN ANALYZE DELETE FROM {0}; COMMIT'):
            data = self._explain(sql)
            self._assert_explained(
                data, *[('skipped', None, None)] * (sql.count(' {0}') +
                                                    ('COMMIT' in sql)))
            self.assertTrue(data['explain_results'][0]['message'])
            self.assertEqual(data['status'], 'Success')
        data = self._explain('SET work_mem = 100; SELECT 1')
        self.assertEqual([r['status'] for r in data['explain_results']],
                         ['skipped', 'ok'])
        self._assert_rows(5)

    def check_explain_end_transaction(self):
        def explain(sql, analyze=False):
            self._set_option('server_cursor', server_cursor)
            try:
                return self._explain(sql, analyze)
            finally:
                self._set_option('server_cursor', False)

        self._add_rows()
        for server_cursor in (False, True):
            for sql in ('COMMIT;', 'ROLLBACK;'):
                # The transaction must stay open, with what was done in it.
                old = self._run('BEGIN; DELETE FROM {0}'.format(self.table))
                data = explain(sql)
                self.assertEqual(data['transaction_status'], 2)
                self._assert_rows(0)
                self._run('ROLLBACK;')
                self._assert_rows(5)
                self._assert_explained(data, ('skipped', None, None))
                self.assertNotEqual(data['execution_id'], old['execution_id'])

                # It is run with ANALYZE.
                self._run('BEGIN; SELECT 1')
                data = explain(sql, True)
                self.assertEqual(data['transaction_status'], 0)
                self._assert_explained(
                    data, ('not_explainable', sql[:-1], None))

    def check_explain_generic_plan(self):
        if self._connection().conn.info.server_version < 160000:
            self.skipTest('GENERIC_PLAN needs PostgreSQL 16.')
        data = self._explain('SELECT * FROM {0} WHERE id = $1; SELECT 1',
                             generic_plan=True)
        self._assert_explained(data, *[('ok', 'EXPLAIN', None)] * 2)

    def check_explain_analyze(self):
        self._add_rows()
        data = self._explain(
            "CREATE TEMP TABLE {0}_t(a int); SELECT * FROM {0};"
            "UPDATE {0} SET v = 'y' WHERE id < 3; SHOW work_mem;"
            "DO $$ BEGIN UPDATE {0} SET v = 'z' WHERE id = 5; END $$;"
            "EXPLAIN (FORMAT JSON, ANALYZE) SELECT 1; "
            "ALTER TABLE {0}_t ADD b int", True)
        self._assert_explained(
            data, ('not_explainable', 'CREATE TABLE', None),
            ('ok', 'EXPLAIN', None), ('ok', 'EXPLAIN', None),
            ('not_explainable', 'SHOW', None), ('not_explainable', 'DO', None),
            ('ok', 'EXPLAIN', None), ('not_explainable', 'ALTER TABLE', None))
        self.assertEqual(
            data['explain_results'][1]['plan'][0]['Plan']['Actual Rows'], 5)
        self.assertEqual(data['transaction_status'], 0)
        self._run('ROLLBACK')
        self._assert_rows(2, "v = 'y'")
        self._assert_rows(1, "v = 'z'")

    def check_explain_analyze_error(self):
        self._add_rows()
        data = self._explain_error('DELETE FROM {0}; SELECT 1 / 0', True)
        self.assertIn('division by zero', data['errormsg'])
        self.assertEqual(data['data']['transaction_status'], 0)
        self._assert_rows(5)
        # The same as when the script is run.
        self._start('DELETE FROM {0}; SELECT 1 / 0'.format(self.table))
        self._poll_error()
        self._assert_rows(5)

    def check_explain_analyze_transaction(self):
        self._add_rows()
        self._explain_error(
            'BEGIN; DELETE FROM {0} WHERE id = 1; COMMIT;'
            'DELETE FROM {0} WHERE id = 2; SELECT 1 / 0', True)
        self._assert_rows(4)
        data = self._explain('DELETE FROM {0}; ROLLBACK; SELECT 1', True)
        self.assertEqual(data['transaction_status'], 0)
        self._assert_rows(4)
        # The script leaves its transaction open.
        data = self._explain('BEGIN; DELETE FROM {0}', True)
        self.assertEqual(data['transaction_status'], 2)
        self._assert_rows(0)
        self._run('ROLLBACK;')
        self._assert_rows(4)

    def check_explain_analyze_chain(self):
        self._add_rows()
        for end, name in (('COMMIT', 'COMMIT'), ('END WORK', 'COMMIT'),
                          ('ROLLBACK TRANSACTION', 'ROLLBACK'),
                          ('abort', 'ROLLBACK')):
            sql = 'DELETE FROM {0}; ' + end + ' /* c */ AND CHAIN;' \
                  'DELETE FROM {0}'
            data = self._explain_error(sql, True)
            message = name + ' AND CHAIN can only be used in transaction ' \
                             'blocks'
            self.assertIn(message, data['errormsg'])
            self.assertEqual(data['data']['statement_index'], 1)
            self._assert_rows(5)
            # The same as when the script is run.
            self._start(sql.format(self.table))
            self.assertIn(message, self._poll_error()['errormsg'])
            self._assert_rows(5)

        # It is allowed in a transaction of the script or the user.
        data = self._explain('SELECT 1; BEGIN; DELETE FROM {0} WHERE id = 1;'
                             'COMMIT AND CHAIN; DELETE FROM {0}', True)
        self.assertEqual(data['transaction_status'], 2)
        data = self._explain('SELECT 1; ROLLBACK AND CHAIN; SELECT 1', True)
        self.assertEqual(data['transaction_status'], 2)
        self._run('ROLLBACK;')
        self._assert_rows(4)

        data = self._explain('DELETE FROM {0} WHERE id = 2;'
                             'COMMIT AND NO CHAIN; SELECT 1', True)
        self.assertEqual(data['transaction_status'], 0)
        self._assert_rows(3)
        self._explain('DELETE FROM {0}; SELECT 1', True)
        self._assert_rows(0)

    def check_explain_analyze_no_auto_commit(self):
        self._add_rows()
        self._set_option('auto_commit', False)
        data = self._explain('DELETE FROM {0}; SELECT 1', True)
        self.assertEqual(data['transaction_status'], 2)
        self._run('ROLLBACK;')
        self._assert_rows(5)
        data = self._explain_error('DELETE FROM {0}; SELECT 1 / 0', True)
        self._run('ROLLBACK;')
        self._assert_rows(5)

    def check_explain_analyze_single(self):
        # It can't be run in a transaction.
        self._assert_explained(self._explain('VACUUM {0}', True),
                               ('not_explainable', 'VACUUM', None))

    def check_explain_error(self):
        sql = "SELECT 'é', '{0}';\n SELECT 2;  SELECT 1,\n  nothing; SELECT 3"
        for analyze in (False, True):
            data = self._explain_error(sql, analyze)
            position = data['data']
            self.assertEqual(position['statement_index'], 2)
            self.assertEqual(position['statement_start_line'], 2)
            self.assertEqual(position['statement_start_col'], 12)
            # The place of the error in the script is found from these.
            text = data['errormsg']
            line = int(re.search(r'LINE (\d+)', text).group(1))
            char = int(re.search(r'Character: (\d+)', text).group(1))
            script = sql.format(self.table)
            self.assertEqual(position['statement_start_line'] + line - 1, 3)
            self.assertEqual(
                position['statement_start'] + char - 1 -
                position['explain_prefix_length'], script.index('nothing'))
        data = self._explain_error('SELECT 1; DROP TABLE {0}_none', True)
        self.assertEqual(data['data']['explain_prefix_length'], 0)
        # They are not there for other scripts.
        self._start('SELECT nothing')
        self.assertNotIn('statement_index', self._poll_error()['data'])

    def check_explain_cancel(self):
        self._add_rows()
        self._start_explain(
            'DELETE FROM {0}; SELECT pg_sleep(60); SELECT 1', True)
        time.sleep(1)
        self._cancel()
        self.assertIn('cancel', self._poll_error()['errormsg'])
        self._assert_rows(5)
        # Most of the time goes by between statements that are this short.
        self._start_explain('DELETE FROM {0};' + 'SELECT 1;' * 20000, True)
        time.sleep(0.5)
        self._cancel()
        self.assertIn('cancel', self._poll_error()['errormsg'])
        self._assert_rows(5)

    def check_explain_cancel_between(self):
        self._add_rows()
        conn = self._connection()
        cursor = conn.conn.cursor_factory
        execute = cursor.execute_single

        def execute_single(cur, query):
            execute(cur, query)
            if b'DELETE' in (query if isinstance(query, bytes) else b''):
                # What cancelling does when no statement is running.
                conn._Connection__execution.is_cancelled = True

        with patch.object(cursor, 'execute_single', execute_single):
            data = self._explain_error('DELETE FROM {0}; SELECT 1', True)
        self.assertIn('cancel', data['errormsg'])
        self._assert_rows(5)
        with patch.object(cursor, 'execute_single', execute_single):
            data = self._explain_error('SELECT 1; DELETE FROM {0}', True)
        self._assert_rows(5)
        # The next script is not affected.
        self._assert_explained(self._explain('SELECT 1; SELECT 2'),
                               *[('ok', 'EXPLAIN', None)] * 2)

    def check_explain_event_loops(self):
        test_thread = threading.current_thread()
        new_event_loop = asyncio.new_event_loop
        created = []

        def count():
            if threading.current_thread() is not test_thread:
                created.append(1)
            return new_event_loop()

        with patch('asyncio.events.new_event_loop', count), \
                patch('asyncio.new_event_loop', count):
            for analyze in (False, True):
                data = self._explain('SELECT 1;' * 50, analyze)
                self.assertEqual(len(data['explain_results']), 50)
        self.assertEqual(len(created), 2)

    def check_explain_row_limit(self):
        self._add_rows()
        for limit in (1, 100):
            self._set_limit(limit)
            for analyze in (False, True):
                data = self._explain(
                    'SELECT * FROM {0}; SELECT * FROM {0} a, {0} b', analyze)
                self._assert_explained(data, *[('ok', 'EXPLAIN', None)] * 2)
                self.assertFalse(data['rows_truncated'])
                data = self._explain('SELECT * FROM {0} a, {0} b', analyze)
                self.assertFalse(data['rows_truncated'])
        # In text format a plan has a row for each line.
        self._set_limit(1)
        data = self._explain('SELECT * FROM {0} a, {0} b', format='text')
        self.assertGreater(len(data['result']), 1)

    def check_explain_single(self):
        self._add_rows()
        data = self._explain('-- c\nDELETE FROM {0}; -- done')
        self.assertIsNone(data['explain_results'])
        self.assertIn('Plan', json.loads(data['result'][0][0])[0])
        self.assertEqual(self._run('SELECT 1; SELECT 2')['explain_results'],
                         None)
        self._patch(MAX_SETS, return_value=None)
        data = self._explain('DELETE FROM {0}')
        self.assertIsNone(data['explain_results'])
        self.assertIn('Plan', json.loads(data['result'][0][0])[0])
        self._assert_rows(5)

    def check_explain_connection_lost(self):
        self._start_explain(
            'SELECT 1; SELECT pg_terminate_backend(pg_backend_pid())', True)
        while True:
            response = self.tester.get(
                '/sqleditor/poll/{0}'.format(self.trans_id))
            data = self._json(response)
            if data['data'] is None or data['data'].get('status') != 'Busy':
                break
        self.assertEqual(response.status_code, 503)
        self.assertEqual(data['info'], 'CONNECTION_LOST')
        self._restart()

    def _run_two_tables(self, end=''):
        """Read two tables that have the same keys in one script."""
        self._run(
            "DROP TABLE IF EXISTS {0}_b; CREATE TABLE {0}_b(id int PRIMARY "
            "KEY, w text); INSERT INTO {0} SELECT g, 'a' FROM "
            "generate_series(1, 5) g; INSERT INTO {0}_b SELECT g, 'b' FROM "
            "generate_series(1, 5) g".format(self.table))
        return self._run('SELECT * FROM {0} ORDER BY id;'
                         'SELECT * FROM {0}_b ORDER BY id'.format(self.table) +
                         end)

    def _save(self, data=None, index=None, **changes):
        """Save changes, given by kind as a list of rows."""
        body = {'updated': {}, 'added': {}, 'added_index': {}, 'deleted': {},
                'delete_all': changes.pop('delete_all', False),
                'columns': []}
        for kind, rows in changes.items():
            body[kind] = {str(i): row for i, row in enumerate(rows)}
        if 'added' in changes:
            body['added_index'] = {
                str(i): str(i) for i in range(len(changes['added']))}
        if data is not None:
            body.update(self._ids(data, index))
        return self._post_save(body)

    def _post_save(self, body):
        return self.tester.post(
            '/sqleditor/save/{0}'.format(self.trans_id),
            data=json.dumps(body), content_type='html/json')

    def _assert_saved(self, response, saved=True):
        self.assertEqual(response.status_code, 200)
        data = self._json(response)['data']
        self.assertEqual(data['status'], saved, data['result'])
        return data

    @staticmethod
    def _update(key, **values):
        return {'err': False, 'data': values, 'primary_keys': {'id': key}}

    def _read(self, sql):
        """Read from another connection, which keeps the results."""
        connection = utils.get_db_connection(
            self.db_name, self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'])
        try:
            cur = connection.cursor()
            cur.execute(sql.format(self.table))
            return [tuple(row) for row in cur.fetchall()]
        finally:
            connection.close()

    def _run_elsewhere(self, *statements):
        """Run statements in another connection, which keeps the results."""
        connection = utils.get_db_connection(
            self.db_name, self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'])
        try:
            connection.autocommit = True
            for sql in statements:
                connection.execute(sql.format(self.table))
        finally:
            connection.close()

    def _assert_tables(self, a=None, b=None):
        """Compare both tables with rows that differ from the initial."""
        for table, column, initial, changes in (
                ('{0}', 'v', 'a', a), ('{0}_b', 'w', 'b', b)):
            expected = dict.fromkeys(range(1, 6), initial)
            expected.update(changes or {})
            self.assertEqual(
                dict(self._read('SELECT id, {0} FROM '.format(column) +
                                table)),
                {k: v for k, v in expected.items() if v is not None})

    def check_edit(self):
        data = self._run_two_tables()
        # The command object, for a single result, knows nothing of them.
        self.assertFalse(self._command()[1].can_edit())
        # The last one is described by poll().
        for opened in (self._open(data, 0), data, self._open(data, 1)):
            self.assertTrue(opened['can_edit'])
            self.assertTrue(opened['can_insert'])
            self.assertEqual(list(opened['primary_keys']), ['id'])
            self.assertEqual(opened['client_primary_key'], '__temp_PK')
            self.assertFalse(opened['has_oids'])
            self.assertTrue(all(c['is_editable'] for c in opened['colinfo']))
        saved = self._assert_saved(self._save(
            data, 0, updated=[self._update(2, v='x')]))
        self.assertEqual(saved['transaction_status'], 0)
        self._assert_tables(a={2: 'x'})
        self._assert_saved(self._save(
            data, 1, updated=[self._update(3, w='y')]))
        self._assert_saved(self._save(data, 0, deleted=[{'id': 1}]))
        self._assert_tables(a={2: 'x', 1: None}, b={3: 'y'})
        # The result sets are as they were when the script was run.
        self.assertEqual(self._open(data, 0)['result'],
                         [[i, 'a'] for i in range(1, 6)])
        # Without telling which one it is for, nothing is saved.
        self._assert_saved(self._save(updated=[self._update(4, v='z')]),
                           saved=False)
        self._assert_tables(a={2: 'x', 1: None}, b={3: 'y'})

    def check_edit_command_last(self):
        data = self._run_two_tables("; SET work_mem = '5MB'")
        self.assertFalse(data['can_edit'])
        self.assertTrue(self._open(data, 1)['can_edit'])
        self._assert_saved(self._save(
            data, 1, updated=[self._update(3, w='y')]))
        # Nothing is known yet about one that was not opened.
        self._assert_saved(self._save(
            data, 0, updated=[self._update(3, v='y')]), saved=False)
        self._assert_tables(b={3: 'y'})

    def check_edit_add(self):
        data = self._run_two_tables()
        self._open(data, 0)
        saved = self._assert_saved(self._save(
            data, 0, added=[{'err': False, 'data': {'id': 7, 'v': 'new'}}]))
        self.assertEqual(
            [r['row_added'] for r in saved['query_results']
             if r['row_added']], [{'0': {'id': 7, 'v': 'new'}}])
        self._assert_tables(a={7: 'new'})

    def check_edit_delete_all(self):
        data = self._run_two_tables()
        self._open(data, 0)
        # Only the rows that were loaded are sent.
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 1}, {'id': 2}], delete_all=True))
        self._assert_tables(a=dict.fromkeys(range(1, 6)))

        self._run("INSERT INTO {0} VALUES (1, 'a'), (2, 'a'), (3, 'a'), "
                  "(4, 'a'), (5, 'a')".format(self.table))
        data = self._run('SELECT * FROM {0} WHERE id < 4;'
                         'SELECT * FROM {0}_b WHERE id > 1'.format(self.table))
        self._open(data, 0)
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 1}], delete_all=True))
        self._assert_tables(a={1: None, 2: None, 3: None})
        self._assert_saved(self._save(
            data, 1, deleted=[{'id': 2}], delete_all=True))
        self._assert_tables(a={1: None, 2: None, 3: None},
                            b={2: None, 3: None, 4: None, 5: None})

    def check_edit_delete_all_after_changes(self):
        data = self._run_two_tables()
        self._open(data, 0)
        self._assert_saved(self._save(data, 0, deleted=[{'id': 1}]))
        self._assert_saved(self._save(
            data, 0, updated=[self._update(2, id=20), self._update(3, v='x')],
            added=[{'err': False, 'data': {'id': 7, 'v': 'new'}}]))
        self._assert_tables(a={1: None, 2: None, 3: 'x', 20: 'a', 7: 'new'})
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 20}, {'id': 3}, {'id': 7}],
            delete_all=True))
        self._assert_tables(a=dict.fromkeys(range(1, 6)))

    def check_edit_delete_all_after_reload(self):
        data = self._run_two_tables()
        self._open(data, 0)
        self._assert_saved(self._save(data, 0, deleted=[{'id': 1}]))
        self._assert_saved(self._save(
            data, 0, updated=[self._update(2, id=20)]))
        # It is read-only for a moment, then loaded as before.
        self.editable.return_value = False
        self.assertFalse(self._open(data, 0)['can_edit'])
        self.editable.return_value = True
        self.assertTrue(self._open(data, 0)['can_edit'])
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 3}], delete_all=True))
        self._assert_tables(a=dict.fromkeys(range(1, 6)))
        # The keys are those of one result set, and of one script.
        self._assert_saved(self._save(
            data, 1, deleted=[{'id': 3}], delete_all=True))
        self._assert_tables(a=dict.fromkeys(range(1, 6)),
                            b=dict.fromkeys(range(1, 6)))
        self._run_two_tables("; TRUNCATE {0}".format(self.table))
        self._run("INSERT INTO {0} VALUES (1, 'a')".format(self.table))
        data = self._run_two_tables_again()
        self._open(data, 0)
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 1}], delete_all=True))
        self.assertEqual(self._read('SELECT * FROM {0}'), [])

    def check_edit_delete_all_other_keys(self):
        data = self._run_two_tables()
        self._open(data, 0)
        # One takes the key another one had, and one gets its own key back.
        for key, new in ((1, 10), (2, 1), (3, 30), (30, 3), (4, 40)):
            self._assert_saved(self._save(
                data, 0, updated=[self._update(key, id=new)]))
        self._assert_saved(self._save(data, 0, deleted=[{'id': 40}]))
        # This one is not in the result set, so it stays.
        self._run_elsewhere("INSERT INTO {0} VALUES (2, 'other')")
        self._assert_tables(a={2: 'other', 4: None, 10: 'a'})
        # None of those with another key are loaded by the client.
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 5}], delete_all=True))
        self.assertEqual(self._read('SELECT * FROM {0}'), [(2, 'other')])

    def check_edit_delete_all_added(self):
        def add(*keys):
            self._assert_saved(self._save(data, 0, added=[
                {'err': False, 'data': {'id': key, 'v': 'new'}}
                for key in keys]))

        data = self._run_two_tables()
        self._open(data, 0)
        add(7, 8, 9)
        self._assert_saved(self._save(data, 0, deleted=[{'id': 1},
                                                        {'id': 8}]))
        # One gets the key of a row that was deleted.
        add(1)
        self._assert_saved(self._save(
            data, 0, updated=[self._update(9, id=90)]))
        # One that fails is not in the table, and this one is of others.
        self._assert_saved(self._save(data, 0, added=[
            {'err': False, 'data': {'id': 20, 'v': 'new'}},
            {'err': False, 'data': {'id': 2, 'v': 'new'}}]), saved=False)
        self._run_elsewhere("INSERT INTO {0} VALUES (20, 'other')")
        self._open(data, 0)
        self._assert_tables(a={1: 'new', 7: 'new', 90: 'new', 20: 'other'})
        # The client only sends the rows of the page that is shown.
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 5}], delete_all=True))
        self.assertEqual(self._read('SELECT * FROM {0}'), [(20, 'other')])

    def check_edit_delete_all_empty(self):
        data = self._run('SELECT * FROM {0}; SELECT 1'.format(self.table))
        self._open(data, 0)
        self._assert_saved(self._save(data, 0, added=[
            {'err': False, 'data': {'id': key, 'v': 'new'}}
            for key in (1, 2, 3)]))
        self._assert_saved(self._save(data, 0, deleted=[{'id': 1}]))
        self.assertEqual(self._read('SELECT id FROM {0} ORDER BY id'),
                         [(2,), (3,)])
        self._run_elsewhere("INSERT INTO {0} VALUES (4, 'other')")
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 2}], delete_all=True))
        self.assertEqual(self._read('SELECT * FROM {0}'), [(4, 'other')])

    def check_edit_delete_all_trigger(self):
        data = self._run_two_tables()
        function = self.table + '_f'
        self._run_elsewhere(
            'CREATE FUNCTION ' + function + '() RETURNS trigger LANGUAGE '
            'plpgsql AS $$BEGIN NEW.id = NEW.id + 100; RETURN NEW; END$$',
            'CREATE TRIGGER t BEFORE UPDATE ON {0} FOR EACH ROW EXECUTE '
            'PROCEDURE ' + function + '()')
        try:
            self._open(data, 0)
            self._assert_saved(self._save(
                data, 0, updated=[self._update(1, id=10)]))
            self._assert_tables(a={1: None, 110: 'a'})
            # The key changes even if the client only changed another column.
            self._assert_saved(self._save(
                data, 0, updated=[self._update(3, v='x')]))
            self._assert_tables(a={1: None, 110: 'a', 3: None, 103: 'x'})
            self._assert_saved(self._save(
                data, 0, deleted=[{'id': 2}], delete_all=True))
            self._assert_tables(a=dict.fromkeys(range(1, 6)))
        finally:
            self._run_elsewhere('DROP FUNCTION ' + function + '() CASCADE')

    def check_edit_not_updatable(self):
        self._run("INSERT INTO {0} VALUES (1, 'a')".format(self.table))
        data = self._run(
            "SELECT 1 AS id; SELECT v FROM {0}; SELECT count(*) FROM {0};"
            "SELECT a.id, b.oid FROM {0} a, pg_class b LIMIT 1;"
            "SELECT * FROM {0}".format(self.table))
        self.assertTrue(data['can_edit'])
        for index in range(4):
            opened = self._open(data, index)
            self.assertFalse(opened['can_edit'])
            self.assertFalse(opened['can_insert'])
            self.assertIsNone(opened['primary_keys'])
            self._assert_saved(self._save(
                data, index, updated=[self._update(1, v='x')]), saved=False)
        self.assertEqual(self._read('SELECT v FROM {0}'), [('a',)])

    def check_edit_columns(self):
        data = self._run_two_tables(
            '; SELECT id, v AS other, v, upper(v) AS u FROM {0}'.format(
                self.table))
        opened = self._open(data, 2)
        self.assertEqual([c['is_editable'] for c in opened['colinfo']],
                         [True, False, True, False])
        # The details of the others are still their own.
        self._open(data, 0)
        self._open(data, 1)
        self._assert_saved(self._save(
            data, 2, updated=[self._update(2, v='x', other='y', u='z')]))
        self._assert_saved(self._save(
            data, 1, updated=[self._update(2, w='q')]))
        self._assert_tables(a={2: 'x'}, b={2: 'q'})

    def check_edit_row_gone(self):
        data = self._run_two_tables()
        self._open(data, 0)
        self._assert_saved(self._save(data, 0, deleted=[{'id': 1}]))
        for changes in (
                dict(updated=[self._update(2, v='x'),
                              self._update(1, v='x')]),
                dict(deleted=[{'id': 1}, {'id': 2}])):
            saved = self._assert_saved(self._save(data, 0, **changes),
                                       saved=False)
            self.assertIn('was not applied', saved['result'])
            self.assertEqual(saved['transaction_status'], 0)
            self._assert_tables(a={1: None})

    def check_edit_table_replaced(self):
        data = self._run_two_tables()
        self._open(data, 0)
        self._run_elsewhere('ALTER TABLE {0} RENAME TO {0}_c',
                            'CREATE TABLE {0} AS SELECT * FROM {0}_c')
        saved = self._assert_saved(self._save(
            data, 0, updated=[self._update(1, v='x')]), saved=False)
        self.assertIn('has been changed', saved['result'])
        self._assert_tables()

    def check_edit_preference_off(self):
        data = self._run_two_tables()
        self._open(data, 0)
        self.editable.return_value = False
        # Those that were editable before are not any more.
        for index in (0, 1):
            self._assert_saved(self._save(
                data, index, updated=[self._update(1, v='x', w='x')]),
                saved=False)
            opened = self._open(data, index)
            self.assertFalse(opened['can_edit'])
            self.assertIsNone(opened['primary_keys'])
        data = self._run_two_tables_again()
        self.assertFalse(data['can_edit'])
        self.assertIsNone(data['primary_keys'])
        self._assert_saved(self._save(
            data, 1, updated=[self._update(1, w='x')]), saved=False)
        self._assert_tables()

    def _run_two_tables_again(self):
        return self._run('SELECT * FROM {0}; SELECT * FROM {0}_b'.format(
            self.table))

    def check_edit_single(self):
        self._run("INSERT INTO {0} VALUES (1, 'a')".format(self.table))
        for editable in (True, False):
            self.editable.return_value = editable
            data = self._run("SET work_mem = '5MB'; SELECT * FROM " +
                             self.table)
            self.assertTrue(data['can_edit'])
            self.assertEqual(list(data['primary_keys']), ['id'])
            self.assertTrue(self._open(data, 1)['can_edit'])
            self._assert_saved(self._save(
                data, 1, updated=[self._update(1, v='x')]))
            self.assertEqual(self._read('SELECT v FROM {0}'), [('x',)])
            self._assert_saved(self._save(updated=[self._update(1, v='a')]))
            self.assertEqual(self._read('SELECT v FROM {0}'), [('a',)])

    def check_edit_truncated(self):
        self._run_two_tables()
        self._set_limit(3)
        data = self._run('SELECT * FROM {0}; SELECT * FROM {0}_b WHERE id < 3;'
                         'SELECT * FROM {0}_b'.format(self.table))
        self.assertTrue(data['rows_truncated'])
        self.assertFalse(data['can_edit'])
        for index, editable in ((0, False), (1, True), (2, False)):
            opened = self._open(data, index)
            self.assertEqual(opened['can_edit'], editable)
            self._assert_saved(self._save(
                data, index, updated=[self._update(1, v='x', w='x')]),
                saved=editable)
        self._assert_saved(self._save(
            data, 0, deleted=[{'id': 1}], delete_all=True), saved=False)
        self._assert_tables(b={1: 'x'})

    def check_edit_stale(self):
        first = self._run_two_tables()
        self._open(first, 0)
        data = self._run_two_tables_again()
        self._open(data, 0)
        for stale, index in ((first, 0), (first, 1), (data, 2)):
            response = self._save(
                stale, index, updated=[self._update(1, v='x', w='x')])
            self.assertEqual(response.status_code, 410)
            self.assertEqual(self._json(response)['info'], 'RESULT_SET_GONE')
        self._assert_tables()

    def check_edit_invalid_parameters(self):
        data = self._run_two_tables()
        for ids in ({'execution_id': data['execution_id']},
                    {'result_index': 1},
                    {'execution_id': data['execution_id'],
                     'result_index': 'x'}):
            response = self._post_save(dict(
                ids, updated={'0': self._update(1, w='x')}))
            self.assertEqual(response.status_code, 400)
        self._assert_tables()

    def check_edit_connection_lost(self):
        data = self._run_two_tables()
        self._connection().conn.pgconn.finish()
        response = self._save(data, 1, updated=[self._update(1, w='x')])
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self._json(response)['info'], 'CONNECTION_LOST')
        self._assert_tables()
        self._restart()

    def check_edit_transaction_end(self):
        self._run_two_tables()
        self._set_option('auto_commit', False)
        data = self._run_two_tables_again()
        self._open(data, 0)
        self._assert_saved(self._save(
            data, 0, updated=[self._update(1, v='x')]))
        self.assertFalse(self._run_toolbar(self.sql_end)['can_edit'])
        for index in (0, 1):
            opened = self._open(data, index)
            self.assertFalse(opened['can_edit'])
            self.assertIsNone(opened['primary_keys'])
            self._assert_saved(self._save(
                data, index, updated=[self._update(2, v='x', w='x')]),
                saved=False)
        self._assert_tables(a={1: 'x'} if self.sql_end == 'COMMIT;' else None)

    def check_edit_script_boundary(self):
        self._run_two_tables()
        data = self._run(
            "BEGIN; SAVEPOINT s; UPDATE {0} SET v = 'temporary';"
            "SELECT * FROM {0} ORDER BY id; {1};"
            "SELECT * FROM {0}_b ORDER BY id; SELECT 1".format(
                self.table, self.sql_end))
        before, after = [res['index'] for res in data['result_sets']
                         if res['kind'] == 'rows'][:2]
        opened = self._open(data, before)
        self.assertFalse(opened['can_edit'])
        self.assertFalse(opened['can_insert'])
        self.assertIsNone(opened['primary_keys'])
        for changes in (dict(updated=[self._update(1, v='x')]),
                        dict(deleted=[{'id': 1}], delete_all=True)):
            saved = self._assert_saved(
                self._save(data, before, **changes), saved=False)
            self.assertIn('read-only', saved['result'])
        # It can still be read and downloaded.
        self.assertEqual(opened['result'],
                         [[i, 'temporary'] for i in range(1, 6)])
        self.assertIn('temporary', self._download(data, before))
        # One that came later is not affected.
        self.assertTrue(self._open(data, after)['can_edit'])
        self._assert_saved(self._save(
            data, after, updated=[self._update(1, w='y')]))

    def _run_toolbar(self, sql):
        self._start(sql)
        return self._poll()

    def check_edit_in_transaction(self):
        self._run_two_tables()
        self._set_option('auto_commit', False)
        data = self._run_two_tables_again()
        self._open(data, 0)
        saved = self._assert_saved(self._save(
            data, 0, updated=[self._update(1, v='x')]))
        self.assertEqual(saved['transaction_status'], 2)
        self._assert_tables()
        # One that fails does not undo the one before.
        saved = self._assert_saved(self._save(
            data, 0, updated=[self._update(9, v='x')]), saved=False)
        self.assertEqual(saved['transaction_status'], 2)
        # Auto-commit is looked at when saving.
        self._set_option('auto_commit', True)
        self._assert_saved(self._save(
            data, 1, updated=[self._update(1, w='x')]))
        self._assert_tables(a={1: 'x'}, b={1: 'x'})

    def check_preference_off(self):
        self.max_sets.return_value = None
        data = self._run('SELECT 1; SELECT 2')
        self.assertEqual(data['result'], [[2]])
        self.assertEqual(data['result_sets'], [])
        self.assertIsNone(data['active_result_index'])
        self._assert_gone(data, 0)

        # As before, several statements don't stop the last from being edited.
        self._run("INSERT INTO {0} VALUES (1, 'a')".format(self.table))
        data = self._run('SELECT 1; SELECT * FROM ' + self.table)
        self.assertEqual(list(data['primary_keys']), ['id'])

    def check_server_cursor(self):
        self._set_option('server_cursor', True)
        try:
            data = self._run('SELECT 1 AS a')
            self.assertEqual(data['result'], [[1]])
            self.assertTrue(data['server_cursor'])
            self.assertEqual(data['result_sets'], [])
        finally:
            self._set_option('server_cursor', False)

    def check_concurrent_reads(self):
        self._run('SELECT generate_series(1, 5000) AS a;'
                  'SELECT generate_series(1, 5000) * 10 AS a')
        conn = self._connection()
        execution_id = conn.execution_id
        wrong = []

        def read(index, factor):
            try:
                for n in range(200):
                    first = n * 37 % 4000
                    with self.app.app_context():
                        rows = conn.get_result_cursor(
                            execution_id, index).fetchwindow(
                                first, first + 9, _tupples=True)
                    if rows != [((first + i + 1) * factor,)
                                for i in range(10)]:
                        wrong.append(rows)
            except Exception as e:
                wrong.append(e)

        threads = [threading.Thread(target=read, args=args)
                   for args in ((0, 1), (1, 10), (0, 1), (1, 10))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(wrong, [])

    def check_released(self):
        self._run('SELECT 1; SELECT 2')
        conn = self._connection()
        cursor = conn._Connection__async_cursor
        self.assertEqual(len(cursor._results), 1)
        self.assertEqual(len(conn._Connection__execution.results), 2)
        self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        self.assertIsNone(conn._Connection__execution)
        self._restart()

    def check_reset(self):
        self._run('SELECT 1; SELECT 2')
        conn = self._connection()
        old = conn.conn
        with self.app.test_request_context(), \
                patch.object(conn, '_decrypt_password', return_value=(
                    True, None, self.server['db_password'])):
            status, error = conn.reset()
        old.pgconn.finish()
        self.assertTrue(status, error)
        self.assertIsNone(conn.execution_id)
        self._restart()

    def check_preferences(self):
        preferences = Preferences.module('sqleditor')
        with self.app.test_request_context():
            both = {name: preferences.preference(name) for name in
                    ('multi_result_sets', 'multi_result_sets_editable')}
            for shown, editable in ((True, True), (True, False),
                                    (False, True), (False, False)):
                values = dict(zip(both, (shown, editable)))
                with patch.object(
                        preferences, 'preference', side_effect=lambda name:
                        MagicMock(get=lambda: values[name])), \
                        patch.object(Preferences, 'module',
                                     return_value=preferences):
                    self.assertIs(qtp.are_multi_result_sets_editable(),
                                  shown and editable)
        with self.app.test_request_context():
            enabled = preferences.preference('multi_result_sets')
            maximum = preferences.preference('max_result_sets')
            self.assertEqual((maximum.default, maximum.min_val,
                              maximum.max_val), (0, 0, 1000))
            for value, limit, expected in (
                    (False, 0, None), (False, 20, None), (True, 0, 0),
                    (True, 20, 20), (True, -1, 0), (True, 2000, 1000)):
                with patch.object(type(enabled), 'get', autospec=True,
                                  side_effect=lambda pref: value
                                  if pref is enabled else limit), \
                        patch.object(preferences, 'preference',
                                     side_effect={
                                         'multi_result_sets': enabled,
                                         'max_result_sets': maximum}.get):
                    with patch.object(Preferences, 'module',
                                      return_value=preferences):
                        self.assertEqual(qtp.get_max_result_sets(), expected)

    def _initialise(self):
        response = self.tester.post(
            '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'.format(
                self.trans_id, utils.SERVER_GROUP, self.server_id,
                self.db_id),
            data=json.dumps({"dbname": self.db_name}))
        self.assertEqual(response.status_code, 200)

    def _restart(self):
        """Open another Query Tool, for tearDown() to use."""
        self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        self.setUp()

    def _patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    @staticmethod
    def _entry(index, tag, rows=None, affected=None):
        return {'index': index, 'kind': 'command' if rows is None else 'rows',
                'command_tag': tag, 'row_count': rows,
                'rows_truncated': False,
                'rows_affected': affected, 'available': rows is not None}

    @staticmethod
    def _json(response):
        return json.loads(response.data.decode('utf-8'))

    @staticmethod
    def _ids(data, index):
        return {'execution_id': data['execution_id'], 'result_index': index}

    def _query(self, data, index):
        return 'execution_id={execution_id}&result_index={result_index}'. \
            format(**self._ids(data, index))

    def _start(self, sql, explain_plan=None):
        response = self.tester.post(
            '/sqleditor/query_tool/start/{0}'.format(self.trans_id),
            data=json.dumps({'sql': sql, 'explain_plan': explain_plan}),
            content_type='html/json')
        self.assertEqual(response.status_code, 200)
        data = self._json(response)['data']
        self.assertTrue(data['execution_id'])
        return data

    def _poll(self):
        ok, data = poll_for_query_results(
            self.tester, '/sqleditor/poll/{0}'.format(self.trans_id))
        self.assertTrue(ok)
        return data['data']

    def _poll_error(self):
        while True:
            data = self._json(self.tester.get(
                '/sqleditor/poll/{0}'.format(self.trans_id)))
            if data['success'] == 0:
                return data
            self.assertEqual(data['data']['status'], 'Busy')
            time.sleep(0.01)

    def _run(self, sql):
        started = self._start(sql)
        data = self._poll()
        self.assertEqual(data['execution_id'], started['execution_id'])
        return data

    def _start_explain(self, sql, analyze=False, **options):
        return self._start(sql.format(self.table), dict(
            {'format': 'json', 'analyze': analyze, 'verbose': False,
             'costs': True, 'timing': False, 'buffers': False}, **options))

    def _explain(self, sql, analyze=False, **options):
        self._start_explain(sql, analyze, **options)
        data = self._poll()
        for result in data['explain_results'] or []:
            self.assertEqual(result['status'] == 'ok',
                             result['plan'] is not None)
            if result['plan']:
                self.assertEqual('Actual Rows' in result['plan'][0]['Plan'],
                                 analyze)
        return data

    def _explain_error(self, sql, analyze=False, **options):
        self._start_explain(sql, analyze, **options)
        return self._poll_error()

    def _assert_explained(self, data, *expected):
        self.assertEqual(
            [(r['status'], r['command_tag'], r['rows_affected'])
             for r in data['explain_results']], list(expected))
        self.assertEqual(
            [r['statement_index'] for r in data['explain_results']],
            list(range(len(expected))))

    def _assert_rows(self, expected, where='true'):
        self.assertEqual(self._run('SELECT count(*) FROM {0} WHERE {1}'.format(
            self.table, where))['result'], [[str(expected)]])

    def _add_rows(self, first=1):
        self._run("INSERT INTO {0} SELECT g, 'x' FROM generate_series({1}, "
                  "{2}) g".format(self.table, first, first + 4))

    def _get_result_set(self, data, index):
        return self.tester.get('/sqleditor/result_set/{0}/{1}/{2}'.format(
            self.trans_id, data['execution_id'], index))

    def _open(self, data, index):
        response = self._get_result_set(data, index)
        self.assertEqual(response.status_code, 200)
        return self._json(response)['data']

    def _get_window(self, data, index, first, last):
        return self.tester.get(
            '/sqleditor/fetch_window/{0}/{1}/{2}?{3}'.format(
                self.trans_id, first, last, self._query(data, index)))

    def _window(self, data, index, first, last):
        response = self._get_window(data, index, first, last)
        self.assertEqual(response.status_code, 200)
        return self._json(response)['data']

    def _assert_gone(self, data, index, window_only=False):
        responses = [self._get_window(data, index, 1, 1)]
        if not window_only:
            responses.append(self._get_result_set(data, index))
        for response in responses:
            self.assertEqual(response.status_code, 410)
            self.assertEqual(self._json(response)['info'], 'RESULT_SET_GONE')

    def _post_binary(self, row, col, **kwargs):
        return self.tester.post(
            '/sqleditor/download_binary_data/{0}'.format(self.trans_id),
            data=json.dumps(dict(kwargs, rowpos=row, colpos=col)),
            content_type='application/json')

    def _post_download(self, data, index, buffered=True, **kwargs):
        return self.tester.post(
            '/sqleditor/query_tool/download/{0}'.format(self.trans_id),
            data=json.dumps(dict(self._ids(data, index), **kwargs)),
            content_type='application/json', buffered=buffered)

    def _download(self, data, index, status=200, **kwargs):
        response = self._post_download(data, index, **kwargs)
        self.assertEqual(response.status_code, status)
        return response.data.decode('utf-8') if status == 200 else None

    def _assert_save(self, refused):
        response = self.tester.post(
            '/sqleditor/save/{0}'.format(self.trans_id),
            data=json.dumps({
                'updated': {'1': {
                    'err': False, 'data': {'v': 'changed'},
                    'primary_keys': {'id': 1}}},
                'added': {}, 'staged_rows': {}, 'deleted': {},
                'updated_index': {'1': '1'}, 'added_index': {},
                'columns': []}),
            content_type='html/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._json(response)['data']['status'], not refused)
        self.assertEqual(
            self._run('SELECT v FROM ' + self.table)['result'],
            [['a' if refused else 'changed']])

    def _post_limit(self, limit):
        return self.tester.post(
            '/sqleditor/limit/{0}'.format(self.trans_id),
            data=json.dumps(limit), content_type='html/json')

    def _set_limit(self, limit):
        response = self._post_limit(limit)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self._json(response)['data']['status'])

    def _set_option(self, name, value):
        response = self.tester.post(
            '/sqleditor/{0}/{1}'.format(name, self.trans_id),
            data=json.dumps(value), content_type='html/json')
        self.assertEqual(response.status_code, 200)

    def _cancel(self):
        response = self.tester.post(
            '/sqleditor/cancel/{0}'.format(self.trans_id))
        self.assertTrue(self._json(response)['data']['status'])

    def _command(self):
        """Return the id of the session, and its Query Tool command."""
        with self.tester.session_transaction() as sess:
            return sess.sid, pickle.loads(
                sess['gridData'][self.trans_id]['command_obj'])

    def _connection(self):
        sid, command = self._command()
        return get_driver(PG_DEFAULT_DRIVER).managers[sid][
            str(self.server_id)].connections.get(
                CONN_STRING.format(command.conn_id))
