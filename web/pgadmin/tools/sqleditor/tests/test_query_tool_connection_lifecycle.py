##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Query Tool connections stay isolated from each other and from other
tools (issue #10989).

Newly chosen connection ids carry a prefix and a UUID4 hex suffix, so they
cannot match a numeric id. Closing a session releases only the entries it
owns, including a disconnected one, and leaves every other entry alone.
"""

import json
import os
import pickle
import secrets
import uuid
from contextlib import contextmanager
from unittest.mock import patch

from flask_security import login_user
from sqlalchemy import or_

import pgadmin.tools.sqleditor as sqleditor
import config
from config import PG_DEFAULT_DRIVER
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.model import User
from pgadmin.tools.sqleditor.tests.execute_query_test_utils \
    import execute_query
from pgadmin.utils.driver import get_driver
from pgadmin.utils.driver.psycopg3.server_manager import CONN_STRING
from pgadmin.utils.preferences import Preferences
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

_LEGACY_CONN_ID_RANGE = range(1, 9999999)


@contextmanager
def _logged_in_request(app):
    """Run with the test user logged in, outside the shared test client."""
    # In desktop mode the test client runs as the desktop user, not the
    # server mode setup user.
    email = os.environ['PGADMIN_SETUP_EMAIL'] if config.SERVER_MODE \
        else config.DESKTOP_USER
    with app.test_request_context():
        user = User.query.filter(
            or_(User.username == email, User.email == email)).first()
        if user is None:
            raise AssertionError(
                'Test user {0} was not found.'.format(email))
        login_user(user)
        yield user


def _assert_generated_conn_id(test, conn_id, prefix):
    """A new Query Tool id is the prefix plus a UUID4 hex suffix."""
    test.assertTrue(conn_id.startswith(prefix), conn_id)
    suffix = conn_id[len(prefix):]
    test.assertEqual(len(suffix), 32, conn_id)
    int(suffix, 16)
    # UUID4 stores its version in this nibble.
    test.assertEqual(suffix[12], '4', conn_id)


class TestQueryToolConnectionLifecycle(BaseTestGenerator):
    """Opening and closing a Query Tool releases both of its connections
    and no others."""

    scenarios = [
        ('Initialize and close with autocomplete disabled', dict(
            autocomplete=False, disconnect_autocomplete=False,
            drop_autocomplete_id=False)),
        ('Initialize and close with autocomplete opened', dict(
            autocomplete=True, disconnect_autocomplete=False,
            drop_autocomplete_id=False)),
        ('Close releases a disconnected autocomplete entry', dict(
            autocomplete=True, disconnect_autocomplete=True,
            drop_autocomplete_id=False)),
        ('Close a stored command that has no autocomplete id', dict(
            autocomplete=False, disconnect_autocomplete=False,
            drop_autocomplete_id=True)),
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

        self._saved_autocomplete = self._set_autocomplete(self.autocomplete)
        self.addCleanup(self._set_autocomplete, self._saved_autocomplete)

        self.trans_id = str(secrets.choice(_LEGACY_CONN_ID_RANGE))
        self.closed = False
        url = '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'.format(
            self.trans_id, utils.SERVER_GROUP, self.server_id, self.db_id)
        response = self.tester.post(url, data=json.dumps({
            "dbname": self.db_name
        }))
        self.assertEqual(response.status_code, 200)

    def tearDown(self):
        if not self.closed:
            self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        database_utils.disconnect_database(self, self.server_id, self.db_id)

    def runTest(self):
        command = self._command_obj()
        conn_id = command.conn_id
        conn_id_ac = command.conn_id_ac
        _assert_generated_conn_id(self, conn_id, sqleditor._CONN_ID_PREFIX)
        _assert_generated_conn_id(
            self, conn_id_ac, sqleditor._CONN_ID_AC_PREFIX)
        self.assertNotEqual(conn_id, conn_id_ac)

        manager = self._manager()
        main_key = CONN_STRING.format(conn_id)
        ac_key = CONN_STRING.format(conn_id_ac)
        self.assertIn(main_key, manager.connections)
        self.assertTrue(manager.connections[main_key].connected())
        self.assertEqual(manager.connections[main_key].db, self.db_name)

        if self.autocomplete:
            self.assertIn(ac_key, manager.connections)
            self.assertTrue(manager.connections[ac_key].connected())
            if self.disconnect_autocomplete:
                # Drop the physical connection and leave the entry, which
                # is the state close() used to skip.
                with self.app.app_context():
                    manager.connections[ac_key]._release()
                self.assertIn(ac_key, manager.connections)
                self.assertFalse(manager.connections[ac_key].connected())
        else:
            self.assertNotIn(ac_key, manager.connections)

        if self.drop_autocomplete_id:
            self._store_command_without_autocomplete_id()

        response = self.tester.delete(
            '/sqleditor/close/{0}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)
        self.closed = True

        self.assertNotIn(main_key, manager.connections)
        self.assertNotIn(ac_key, manager.connections)

    def _set_autocomplete(self, enabled):
        with _logged_in_request(self.app):
            pref = Preferences.module('sqleditor').preference(
                'autocomplete_on_key_press')
            previous = pref.get()
            ok, err = pref.set(bool(enabled))
            self.assertTrue(ok, err)
            return previous

    def _command_obj(self):
        with self.tester.session_transaction() as sess:
            return pickle.loads(
                sess['gridData'][str(self.trans_id)]['command_obj'])

    def _store_command_without_autocomplete_id(self):
        with self.tester.session_transaction() as sess:
            grid = sess['gridData']
            command = pickle.loads(
                grid[str(self.trans_id)]['command_obj'])
            del command.conn_id_ac
            grid[str(self.trans_id)]['command_obj'] = \
                pickle.dumps(command, -1)
            sess['gridData'] = grid

    def _manager(self):
        driver = get_driver(PG_DEFAULT_DRIVER)
        with self.tester.session_transaction() as sess:
            session_id = sess.sid
        managers = driver.managers.get(session_id, {})
        manager = managers.get(str(self.server_id))
        self.assertIsNotNone(
            manager,
            'No connection manager for server {0}'.format(self.server_id))
        return manager


class TestQueryToolIgnoresNumericConnection(BaseTestGenerator):
    """A numeric connection already bound to database A is not reused when
    the Query Tool opens database B, even if the old random chooser would
    have returned A's id. Closing B leaves A's entry in place."""

    scenarios = [
        ('Opening database B does not reuse a numeric connection to A',
         dict()),
    ]

    def setUp(self):
        database_info = parent_node_dict["database"][-1]
        self.db_name_a = database_info["db_name"]
        self.server_id = database_info["server_id"]
        self.db_id_a = database_info["db_id"]
        db_con = database_utils.connect_database(
            self, utils.SERVER_GROUP, self.server_id, self.db_id_a)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to the database.")

        self.trans_id = None
        self.legacy_id = None
        self.planted = None
        self.db_name_b = 'qt_iso_' + uuid.uuid4().hex[:12]
        self.db_id_b = utils.create_database(self.server, self.db_name_b)
        self.assertTrue(self.db_id_b)

    def tearDown(self):
        if self.trans_id is not None:
            self.tester.delete('/sqleditor/close/{0}'.format(self.trans_id))
        if self.legacy_id is not None:
            manager = self._manager()
            if manager is not None and manager.connection_by_id(
                    self.legacy_id) is not None:
                with _logged_in_request(self.app):
                    manager.release(conn_id=self.legacy_id)
        connection = utils.get_db_connection(
            self.server['db'], self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'], self.server['sslmode'])
        utils.drop_database(connection, self.db_name_b)
        database_utils.disconnect_database(self, self.server_id, self.db_id_a)

    def runTest(self):
        manager = self._manager()
        self.legacy_id = self._unused_numeric_id(manager)
        self.planted = self._open_numeric_connection(
            manager, self.legacy_id, self.db_name_a)
        legacy_key = CONN_STRING.format(self.legacy_id)
        self.assertIs(manager.connections.get(legacy_key), self.planted)
        self.assertEqual(self.planted.db, self.db_name_a)
        self.assertTrue(self.planted.connected())

        self.trans_id = str(secrets.choice(_LEGACY_CONN_ID_RANGE))
        real_choice = sqleditor.secrets.choice

        def choice(population):
            # The id generator this change replaces.
            if population == _LEGACY_CONN_ID_RANGE:
                return int(self.legacy_id)
            return real_choice(population)

        url = '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'.format(
            self.trans_id, utils.SERVER_GROUP, self.server_id, self.db_id_b)
        with patch.object(sqleditor.secrets, 'choice', side_effect=choice):
            response = self.tester.post(url, data=json.dumps({
                "dbname": self.db_name_b
            }))
        self.assertEqual(response.status_code, 200)

        command = self._command_obj()
        self.assertNotEqual(command.conn_id, self.legacy_id)
        self.assertNotEqual(command.conn_id_ac, self.legacy_id)
        _assert_generated_conn_id(
            self, command.conn_id, sqleditor._CONN_ID_PREFIX)
        _assert_generated_conn_id(
            self, command.conn_id_ac, sqleditor._CONN_ID_AC_PREFIX)

        # Identity of the database the session is actually connected to.
        # A write would change the wrong database if the session had been
        # routed onto A's connection.
        ok, result = execute_query(
            self.tester, 'SELECT current_database()',
            '/sqleditor/query_tool/start/{0}'.format(self.trans_id),
            '/sqleditor/poll/{0}'.format(self.trans_id))
        self.assertTrue(ok, result)
        self.assertEqual(result['data']['result'][0][0], self.db_name_b)

        response = self.tester.delete(
            '/sqleditor/close/{0}'.format(self.trans_id))
        self.assertEqual(response.status_code, 200)
        self.trans_id = None

        self.assertNotIn(
            CONN_STRING.format(command.conn_id), manager.connections)
        self.assertNotIn(
            CONN_STRING.format(command.conn_id_ac), manager.connections)
        self.assertIs(manager.connections.get(legacy_key), self.planted)
        self.assertEqual(self.planted.db, self.db_name_a)
        self.assertTrue(self.planted.connected())

    def _unused_numeric_id(self, manager):
        for _ in range(100):
            conn_id = str(secrets.choice(_LEGACY_CONN_ID_RANGE))
            if manager.connection_by_id(conn_id) is None:
                return conn_id
        self.fail('Could not find an unused numeric connection id')

    def _open_numeric_connection(self, manager, conn_id, database):
        with _logged_in_request(self.app):
            conn = manager.connection(
                database=database, conn_id=conn_id,
                auto_reconnect=False, use_binary_placeholder=True,
                array_to_string=True)
            status, msg = conn.connect(
                user=self.server['username'],
                password=self.server['db_password'])
            self.assertTrue(status, msg)
            return conn

    def _command_obj(self):
        with self.tester.session_transaction() as sess:
            return pickle.loads(
                sess['gridData'][str(self.trans_id)]['command_obj'])

    def _manager(self):
        driver = get_driver(PG_DEFAULT_DRIVER)
        with self.tester.session_transaction() as sess:
            session_id = sess.sid
        managers = driver.managers.get(session_id, {})
        return managers.get(str(self.server_id))
