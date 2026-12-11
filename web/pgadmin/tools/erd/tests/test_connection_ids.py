##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""ERD connections never attach to another live connection (issue #11048).

The client picks the ERD transaction id from the same numeric range other
tools once used for connection ids, so the ERD no longer uses it as the
connection id. Each initialisation gets a new prefixed UUID4 id instead.
"""

import json
import os
import secrets
import uuid
from contextlib import contextmanager
from unittest.mock import patch

from flask_security import login_user
from sqlalchemy import or_

import config
from config import PG_DEFAULT_DRIVER
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from pgadmin.model import User
from pgadmin.tools import erd
from pgadmin.tools.erd import _CONN_ID_PREFIX, _SESSION_CONN_IDS
from pgadmin.utils.driver import get_driver
from pgadmin.utils.driver.psycopg3.server_manager import CONN_STRING
from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict
from regression.python_test_utils import test_utils as utils

_NUMERIC_ID_RANGE = range(1, 9999999)


@contextmanager
def _logged_in_request(app):
    """Run with the test user logged in, outside the shared test client."""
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


class TestERDConnectionIds(BaseTestGenerator):
    """An ERD whose transaction id matches a numeric connection already
    open on database A opens its own connection to database B, gets a new
    one each time it initialises, and releases only its own on close,
    including when the close arrives whilst it is still initialising."""

    scenarios = [
        ('ERD does not reuse a numeric connection matching its trans id',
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
        self.closed = True
        self.db_name_b = 'erd_conn_' + uuid.uuid4().hex[:12]
        self.db_id_b = utils.create_database(self.server, self.db_name_b)
        self.assertTrue(self.db_id_b)

    def tearDown(self):
        if not self.closed:
            self.tester.delete(self._url('close', self.db_id_b))
        manager = self._manager()
        if self.trans_id is not None and manager is not None and \
                manager.connection_by_id(self.trans_id) is not None:
            with _logged_in_request(self.app):
                manager.release(conn_id=self.trans_id)
        connection = utils.get_db_connection(
            self.server['db'], self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'], self.server['sslmode'])
        utils.drop_database(connection, self.db_name_b)
        database_utils.disconnect_database(self, self.server_id, self.db_id_a)

    def runTest(self):
        manager = self._manager()
        self.trans_id = self._unused_numeric_id(manager)
        planted = self._open_numeric_connection(
            manager, self.trans_id, self.db_name_a)
        planted_key = CONN_STRING.format(self.trans_id)

        first_id = self._initialize()
        self.assertNotEqual(first_id, self.trans_id)
        first_key = CONN_STRING.format(first_id)
        self.assertEqual(manager.connections[first_key].db, self.db_name_b)
        self.assertTrue(manager.connections[first_key].connected())

        # Later requests use the same connection.
        response = self.tester.get(self._url('prequisite', self.db_id_b))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._session_conn_ids()[self.trans_id], first_id)

        # Initialising again, as the ERD does after a password prompt,
        # replaces the connection rather than leaving the old one open.
        second_id = self._initialize()
        self.assertNotEqual(second_id, first_id)
        self.assertNotIn(first_key, manager.connections)
        second_key = CONN_STRING.format(second_id)
        self.assertEqual(manager.connections[second_key].db, self.db_name_b)

        response = self.tester.delete(self._url('close', self.db_id_b))
        self.assertEqual(response.status_code, 200)
        self.closed = True
        self.assertNotIn(second_key, manager.connections)
        self.assertNotIn(self.trans_id, self._session_conn_ids())

        # A close that lands whilst initialise is opening the connection
        # finds nothing to release, so initialise releases it instead.
        open_connection = erd._get_connection

        def _closed_whilst_opening(*args, **kwargs):
            conn = open_connection(*args, **kwargs)
            erd._pop_conn_id(self.trans_id)
            return conn

        with patch.object(erd, '_get_connection', _closed_whilst_opening):
            response = self.tester.post(
                self._url('initialize', self.db_id_b))
        self.assertEqual(response.status_code, 200)
        third_id = json.loads(response.data.decode('utf-8'))['data']['connId']
        self.assertNotIn(CONN_STRING.format(third_id), manager.connections)
        self.assertNotIn(self.trans_id, self._session_conn_ids())

        self.assertIs(manager.connections.get(planted_key), planted)
        self.assertEqual(planted.db, self.db_name_a)
        self.assertTrue(planted.connected())

    def _initialize(self):
        response = self.tester.post(self._url('initialize', self.db_id_b))
        self.assertEqual(response.status_code, 200)
        self.closed = False
        data = json.loads(response.data.decode('utf-8'))['data']
        self.assertEqual(data['database'], self.db_name_b)
        conn_id = data['connId']
        self.assertTrue(conn_id.startswith(_CONN_ID_PREFIX), conn_id)
        self.assertEqual(
            uuid.UUID(hex=conn_id[len(_CONN_ID_PREFIX):]).version, 4)
        self.assertEqual(self._session_conn_ids()[self.trans_id], conn_id)
        return conn_id

    def _url(self, endpoint, did):
        return '/erd/{0}/{1}/{2}/{3}/{4}'.format(
            endpoint, self.trans_id, utils.SERVER_GROUP, self.server_id, did)

    def _session_conn_ids(self):
        with self.tester.session_transaction() as sess:
            return dict(sess.get(_SESSION_CONN_IDS, {}))

    def _unused_numeric_id(self, manager):
        for _ in range(100):
            conn_id = str(secrets.choice(_NUMERIC_ID_RANGE))
            if manager.connection_by_id(conn_id) is None:
                return conn_id
        self.fail('Could not find an unused numeric connection id')

    def _open_numeric_connection(self, manager, conn_id, database):
        with _logged_in_request(self.app):
            conn = manager.connection(
                database=database, conn_id=conn_id,
                auto_reconnect=False, use_binary_placeholder=True)
            status, msg = conn.connect(
                user=self.server['username'],
                password=self.server['db_password'])
            self.assertTrue(status, msg)
            return conn

    def _manager(self):
        driver = get_driver(PG_DEFAULT_DRIVER)
        with self.tester.session_transaction() as sess:
            session_id = sess.sid
        return driver.managers.get(session_id, {}).get(str(self.server_id))
