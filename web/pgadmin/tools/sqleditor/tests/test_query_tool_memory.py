##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The Query Tool keeps nothing that can no longer be shown: results of the
earlier statements of a script, the connections a tab had before it was
initialised again, and repeated copies of the functions for autocomplete."""

import gc
import importlib
import json
import pickle
import secrets
import threading
from unittest.mock import MagicMock, patch

import pgadmin.tools.sqleditor as sqleditor
from config import PG_DEFAULT_DRIVER
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.tools.sqleditor.tests.execute_query_test_utils \
    import execute_query
from pgadmin.tools.sqleditor.utils import start_running_query
from pgadmin.utils.driver import get_driver
from pgadmin.utils.driver.psycopg3 import connection
from pgadmin.utils.driver.psycopg3.server_manager import CONN_STRING
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

# The package has a function of the same name.
update_module = importlib.import_module(
    'pgadmin.tools.sqleditor.utils.update_session_grid_transaction')


class QueryToolMemoryTest(BaseTestGenerator):
    scenarios = [
        ('Results of earlier statements are freed',
         dict(check='check_earlier_results')),
        ('Initialising a tab again releases its idle connection',
         dict(check='check_reinitialise_idle')),
        ('Initialising a tab again keeps a connection in a transaction, '
         'until the tab is closed',
         dict(check='check_reinitialise_in_transaction')),
        ('Initialising a tab again releases a lost connection',
         dict(check='check_reinitialise_lost')),
        ('Initialising a tab again does not cut off a download',
         dict(check='check_reinitialise_during_download')),
        ('Initialising a tab again does not cut off a download that has not '
         'been read yet',
         dict(check='check_reinitialise_before_download_is_read')),
        ('A download that is never read does not keep the connection',
         dict(check='check_reinitialise_after_unread_download')),
        ('A stored command that cannot be read does not matter',
         dict(check='check_reinitialise_unreadable')),
        ('A query sent just before a tab is initialised again does not bring '
         'back the old connection',
         dict(check='check_reinitialise_before_query_starts')),
        ('A request that ends after a tab is closed does not bring it back',
         dict(check='check_save_after_close')),
        ('A changed copy of what is stored for a tab is saved',
         dict(check='check_save_copy')),
        ('Initialising a View/Edit Data tab again releases its connection',
         dict(check='check_reinitialise_view_data')),
        ('Autocomplete does not add the same functions again',
         dict(check='check_autocomplete_functions')),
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
        self._initialise()

    def tearDown(self):
        self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        database_utils.disconnect_database(self, self.server_id, self.db_id)

    def runTest(self):
        getattr(self, self.check)()

    def check_earlier_results(self):
        data = self._execute(
            "SELECT generate_series(1, 5000); SELECT 1; SELECT 'shown' AS a;")
        self.assertEqual(data['data']['result'], [['shown']])

        cursor = self._connection(self._conn_id()). \
            _Connection__async_cursor
        self.assertEqual(len(cursor._results), 3)
        self.assertEqual(cursor._results[:2], [None, None])
        self.assertIsNotNone(cursor._results[2])

    def check_reinitialise_idle(self):
        self._autocomplete('pg_sleep')
        old = self._command_obj()
        self.assertIsNotNone(self._connection(old.conn_id_ac))
        self._execute('SELECT 1')
        self._initialise()

        self.assertNotEqual(self._conn_id(), old.conn_id)
        self.assertIsNone(self._connection(old.conn_id))
        self.assertIsNone(self._connection(old.conn_id_ac))
        data = self._execute("SELECT 'usable' AS a")
        self.assertEqual(data['data']['result'], [['usable']])

    def check_reinitialise_in_transaction(self):
        old_id = self._conn_id()
        self._execute('BEGIN')
        self._initialise()
        self._initialise()

        old_conn = self._connection(old_id)
        self.assertIsNotNone(old_conn)
        self.assertTrue(old_conn.connected())

        manager = self._manager()
        self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        self.assertNotIn(CONN_STRING.format(old_id), manager.connections)

    def check_reinitialise_lost(self):
        old_id = self._conn_id()
        # Close the socket without the driver noticing yet.
        self._connection(old_id).conn.pgconn.finish()
        self._initialise()
        self.assertIsNone(self._connection(old_id))

    def check_reinitialise_during_download(self):
        old_id = self._conn_id()
        rows = 10000
        self._execute('SELECT generate_series(1, {0}) AS a'.format(rows))
        response = self.tester.post(
            '/sqleditor/query_tool/download/{0}'.format(self.trans_id),
            data={'query': 'unused'}, buffered=False)
        self.assertEqual(response.status_code, 200)
        chunks = response.iter_encoded()
        text = next(chunks)
        self._initialise()
        text += b''.join(chunks)
        response.close()
        self.assertEqual(len(text.split()), rows + 1)

        # The download is over, so nothing keeps the connection any more.
        self._initialise()
        self.assertIsNone(self._connection(old_id))

    def check_reinitialise_before_download_is_read(self):
        old_id = self._conn_id()
        rows = 10000
        download = self._unread_download(rows)
        self._initialise()
        self.assertEqual(len(''.join(download).split()), rows + 1)

        self._initialise()
        self.assertIsNone(self._connection(old_id))

    def check_reinitialise_after_unread_download(self):
        old_id = self._conn_id()
        download = self._unread_download(10)
        del download
        gc.collect()
        self._initialise()
        self.assertIsNone(self._connection(old_id))

    def _unread_download(self, rows):
        """
        Return the generator of a download that has not started. The test
        client would read the first rows, so ask the connection for it.
        """
        self._execute('SELECT generate_series(1, {0}) AS a'.format(rows))
        command = self._command_obj()
        conn = self._connection(command.conn_id)
        with self.app.app_context(), \
                patch.object(connection, 'current_user', MagicMock()):
            ok, gen, _ = conn.execute_on_server_as_csv()
        self.assertTrue(ok, gen)
        return gen(conn, command)

    def check_reinitialise_unreadable(self):
        old_id = self._conn_id()
        with self.tester.session_transaction() as sess:
            grid = sess['gridData']
            grid[self.trans_id]['command_obj'] = b'cno_such_module\nA\n.'
            sess['gridData'] = grid
        self._initialise()
        data = self._execute("SELECT 'usable' AS a")
        self.assertEqual(data['data']['result'], [['usable']])
        manager = self._manager()
        with self.app.test_request_context():
            manager.release(conn_id=old_id)

    def check_reinitialise_before_query_starts(self):
        old_id = self._conn_id()

        def initialise_again():
            thread = threading.Thread(target=self._initialise)
            thread.start()
            thread.join()
            return False

        # This is read between the two times the request saves the tab.
        with patch.object(start_running_query, 'get_display_bytea_as_hex',
                          side_effect=initialise_again) as reading:
            self._start("SELECT 'lost' AS a")
        reading.assert_called_once_with()

        new_id = self._conn_id()
        self.assertNotEqual(new_id, old_id)
        self.assertIsNone(self._connection(old_id))
        data = self._execute("SELECT 'usable' AS a")
        self.assertEqual(data['data']['result'], [['usable']])

        manager = self._manager()
        self._close()
        self.assertNotIn(CONN_STRING.format(new_id), manager.connections)

    def check_save_after_close(self):
        def close(*args):
            self._close()
            return False

        with patch.object(start_running_query, 'get_display_bytea_as_hex',
                          side_effect=close):
            self._start('SELECT 1')
        with self.tester.session_transaction() as sess:
            self.assertNotIn(self.trans_id, sess['gridData'])

    def check_save_copy(self):
        # Another process reads its own copy of the session from the disk.
        command = pickle.dumps(self._command_obj(), -1)
        grid = {self.trans_id: {'command_obj': command}}
        copy = {'command_obj': command, 'changed': True}
        with patch.object(update_module, 'session', {'gridData': grid}):
            update_module.update_session_grid_transaction(
                int(self.trans_id), copy)
        self.assertIs(grid[self.trans_id], copy)

    def check_reinitialise_view_data(self):
        table = 'memory_test_' + secrets.token_hex(4)
        self._execute(
            'CREATE TABLE public.{0} (id integer PRIMARY KEY)'.format(table))
        try:
            data = self._execute(
                "SELECT 'public.{0}'::regclass::oid::integer".format(table))
            table_id = data['data']['result'][0][0]
            manager = self._manager()
            self._close()
            conn_ids = []
            for _ in range(3):
                self._initialise_view_data(table_id)
                conn_ids.append(self._conn_id())
            for conn_id in conn_ids[:2]:
                self.assertIsNone(self._connection(conn_id))
            self.assertTrue(self._connection(conn_ids[2]).connected())

            # One with an open transaction is kept until the tab is closed.
            with self.app.test_request_context(), \
                    patch.object(connection, 'current_user', MagicMock()):
                self._connection(conn_ids[2]).execute_void('BEGIN')
            self._initialise_view_data(table_id)
            conn_ids.append(self._conn_id())
            self.assertTrue(self._connection(conn_ids[2]).connected())
            self._close()
            for conn_id in conn_ids:
                self.assertNotIn(CONN_STRING.format(conn_id),
                                 manager.connections)
        finally:
            self._initialise()
            self._execute('DROP TABLE public.{0}'.format(table))

    def check_autocomplete_functions(self):
        name = 'memory_test_' + secrets.token_hex(4)
        self._execute(
            'CREATE FUNCTION public.{0}(a integer) RETURNS integer '
            "LANGUAGE sql AS 'SELECT 1'".format(name))
        try:
            for _ in range(3):
                self._autocomplete(name)
            with self.tester.session_transaction() as sess:
                key = (sess.sid, int(self.trans_id))
            completer = sqleditor.auto_complete_objects[key]
            functions = completer.dbmetadata['functions']['public']
            self.assertEqual(len(functions[name]), 1)
        finally:
            self._execute('DROP FUNCTION public.{0}(integer)'.format(name))

        # A dropped function is no longer offered.
        self.assertNotIn(name, self._autocomplete(name))

    def _initialise(self):
        response = self.tester.post(
            '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'.format(
                self.trans_id, utils.SERVER_GROUP, self.server_id,
                self.db_id),
            data=json.dumps({"dbname": self.db_name}))
        self.assertEqual(response.status_code, 200)

    def _initialise_view_data(self, table_id):
        response = self.tester.post(
            '/sqleditor/initialize/viewdata/{0}/3/table/{1}/{2}/{3}/{4}'
            .format(self.trans_id, utils.SERVER_GROUP, self.server_id,
                    self.db_id, table_id),
            data=json.dumps({"dbname": self.db_name}))
        self.assertEqual(response.status_code, 200)

    def _close(self):
        response = self.tester.delete(
            '/sqleditor/close/{0}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)

    def _start(self, sql):
        response = self.tester.post(
            '/sqleditor/query_tool/start/{0}'.format(self.trans_id),
            data=json.dumps({"sql": sql, "explain_plan": None}),
            content_type='html/json')
        self.assertEqual(response.status_code, 200)

    def _execute(self, sql):
        ok, data = execute_query(
            tester=self.tester, query=sql,
            start_query_tool_url='/sqleditor/query_tool/start/{0}'.format(
                self.trans_id),
            poll_url='/sqleditor/poll/{0}'.format(self.trans_id))
        self.assertTrue(ok, sql)
        return data

    def _autocomplete(self, name):
        """Return the suggestions after typing most of a function's name."""
        text = 'SELECT ' + name[:-1]
        response = self.tester.post(
            '/sqleditor/autocomplete/{0}'.format(self.trans_id),
            data=json.dumps([text, text]), content_type='html/json')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))['data']
        self.assertTrue(data['status'], data)
        return json.dumps(data['result'])

    def _command_obj(self):
        with self.tester.session_transaction() as sess:
            return pickle.loads(
                sess['gridData'][self.trans_id]['command_obj'])

    def _conn_id(self):
        return self._command_obj().conn_id

    def _manager(self):
        with self.tester.session_transaction() as sess:
            sid = sess.sid
        return get_driver(PG_DEFAULT_DRIVER).managers[sid][
            str(self.server_id)]

    def _connection(self, conn_id):
        return self._manager().connections.get(CONN_STRING.format(conn_id))
