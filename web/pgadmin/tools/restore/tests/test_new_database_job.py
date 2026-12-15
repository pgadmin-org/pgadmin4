##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for the checks made before restoring into a new database."""

import json
import os
import secrets
from unittest.mock import MagicMock, patch

from psycopg.conninfo import conninfo_to_dict

from pgadmin.browser.server_groups.servers.databases.tests import \
    utils as database_utils
from pgadmin.tools.restore import new_database as nd
from pgadmin.tools.restore.tests import FAKE_FD, FAKE_PATH, patch_close
from pgadmin.tools.restore import _open_and_inspect, \
    _validate_new_database_job, use_restore_utility
from pgadmin.utils import server_utils
from pgadmin.utils.ajax import bad_request
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils

OID = 16384
NAME = 'My "DB" naïve'
JOB_URL = '/restore/job/{0}'
RESTORE = 'pgadmin.tools.restore.'


INHERIT_SQL = "pg_has_role(session_user, current_user, 'USAGE')"


class RecordingConn:
    """A connection that records every statement it is asked to run."""

    def __init__(self, row=None, sessions=0, can_create=True,
                 role_row=None, login_can_create=True, login_inherits=True):
        self.row = row
        self.login_inherits = login_inherits
        self.sessions = sessions
        self.can_create = can_create
        self.login_can_create = login_can_create
        self.role_row = role_row
        self.calls = []

    def execute_dict(self, sql, params=None, **kwargs):
        self.calls.append((sql, params))
        row = self.role_row if 'pg_has_role' in sql else self.row
        return True, {'rows': [row] if row else []}

    def execute_scalar(self, sql, params=None, **kwargs):
        self.calls.append((sql, params))
        if INHERIT_SQL in sql:
            return True, self.login_inherits
        if 'rolcreatedb' in sql:
            return True, self.login_can_create \
                if 'session_user' in sql else self.can_create
        return True, self.sessions

    def execute_void(self, sql, params=None, **kwargs):
        self.calls.append((sql, params))
        return True, None

    execute_2darray = execute_dict


class ValidateTargetTestCase(BaseTestGenerator):
    """validate_target refuses every unsafe case and never writes."""

    scenarios = [
        ('Missing target returns None', dict(
            row=None, expected=None)),
        ('Existing target without replace is refused', dict(
            row=dict(oid=OID, datistemplate=False),
            reason='exists', text=NAME)),
        ('Maintenance database is protected with a matching oid', dict(
            row=dict(oid=OID, datistemplate=False), maintenance=NAME,
            replace=True, confirmed=OID, reason='protected')),
        ('Maintenance database is protected without replace', dict(
            row=dict(oid=OID, datistemplate=False), maintenance=NAME,
            reason='protected')),
        ('Template is protected with a matching oid', dict(
            row=dict(oid=OID, datistemplate=True),
            replace=True, confirmed=OID, reason='protected')),
        ('Replace without a confirmed oid needs confirmation', dict(
            row=dict(oid=OID, datistemplate=False), replace=True,
            reason='needs_confirmation', extra={'oid': OID})),
        ('Replace with a stale oid needs confirmation', dict(
            row=dict(oid=OID, datistemplate=False), replace=True,
            confirmed=OID - 1, reason='needs_confirmation',
            extra={'oid': OID})),
        ('A decimal string oid that matches is accepted', dict(
            row=dict(oid=OID, datistemplate=False), replace=True,
            confirmed=str(OID), expected=OID)),
        ('A non-numeric oid needs confirmation', dict(
            row=dict(oid=OID, datistemplate=False), replace=True,
            confirmed='abc', reason='needs_confirmation',
            extra={'oid': OID})),
        ('A boolean oid needs confirmation', dict(
            row=dict(oid=1, datistemplate=False), replace=True,
            confirmed=True, reason='needs_confirmation',
            extra={'oid': 1})),
        ('Other sessions are refused by count only', dict(
            row=dict(oid=OID, datistemplate=False), replace=True,
            confirmed=OID, sessions=2, reason='sessions',
            extra={'sessions': 2}, text='Query Tool')),
        ('A confirmed idle target returns its oid', dict(
            row=dict(oid=OID, datistemplate=False), replace=True,
            confirmed=OID, expected=OID)),
        ('The tree connection is excluded from the count', dict(
            row=dict(oid=OID, datistemplate=False), replace=True,
            confirmed=OID, exclude=4242, expected=OID)),
    ]

    def runTest(self):
        conn = RecordingConn(self.row, getattr(self, 'sessions', 0))
        exclude = getattr(self, 'exclude', None)
        args = (conn, NAME, getattr(self, 'maintenance', 'postgres'),
                getattr(self, 'replace', False),
                getattr(self, 'confirmed', None), exclude)

        with self.app.test_request_context():
            if hasattr(self, 'reason'):
                with self.assertRaises(nd.Refusal) as ctx:
                    nd.validate_target(*args)
                self.assertEqual(ctx.exception.reason, self.reason)
                self.assertEqual(ctx.exception.extra,
                                 getattr(self, 'extra', {}))
                if hasattr(self, 'text'):
                    self.assertIn(self.text, ctx.exception.message)
            else:
                self.assertEqual(nd.validate_target(*args), self.expected)

        self.assertEqual(conn.calls[0][1], {'name': NAME})
        for sql, params in conn.calls:
            self.assertNotIn('DROP', sql.upper())
            self.assertNotIn('CREATE', sql.upper())
            self.assertNotIn('usename', sql)
            self.assertNotIn('application_name', sql)
        if getattr(self, 'expected', None) is not None:
            sql, params = conn.calls[-1]
            self.assertIn('pg_stat_activity', sql)
            if exclude is None:
                self.assertNotIn('exclude', sql)
            else:
                self.assertIn('%(exclude)s', sql)
                self.assertEqual(params['exclude'], exclude)


class ValidatePhaseOneTestCase(BaseTestGenerator):
    """Phase 1 uses the manager's own database as the maintenance
    database, and only a passing plan keeps the descriptor open."""

    scenarios = [
        ('The manager database is protected, and the fd closed', dict(
            row=dict(oid=OID, datistemplate=False), target='maint_x',
            reason='protected')),
        ('A refusal closes the descriptor', dict(
            row=dict(oid=OID, datistemplate=False), target='app',
            reason='exists')),
        ('Replace sent as the text false does not replace', dict(
            row=dict(oid=OID, datistemplate=False), target='app',
            replace='false', confirmed=OID, reason='exists')),
        ('A role that cannot create databases is refused', dict(
            row=None, target='app', can_create=False,
            reason='privilege', status=403)),
        ('A replace by a role that cannot create is refused', dict(
            row=dict(oid=OID, datistemplate=False), target='app',
            replace=True, confirmed=OID, can_create=False,
            reason='privilege', status=403)),
        ('A restore role that cannot create is refused before a drop',
         dict(row=dict(oid=OID, datistemplate=False), target='maint_x2',
              replace=True, confirmed=OID, role='r',
              role_row=dict(member=True, can_create=False),
              reason='privilege', status=403)),
        # pg_restore logs in without the server's Role setting.
        ('A login that cannot create is refused when pg_restore creates',
         dict(row=None, target='app', login_can_create=False,
              reason='privilege', status=403)),
        ('A login that cannot create passes with a Role name that can',
         dict(row=None, target='app', login_can_create=False, role='r',
              role_row=dict(member=True, can_create=True))),
        ('A passing plan targets the manager database on path B', dict(
            row=None, target='app')),
    ]

    @patch_close(FAKE_FD)
    @patch(RESTORE + 'open_utility_file_or_error',
           return_value=(FAKE_PATH, FAKE_FD, None))
    @patch(RESTORE + 'does_utility_exist', return_value=None)
    @patch(RESTORE + 'inspect_archive')
    def runTest(self, inspect_mock, exists_mock, open_mock, close_mock):
        inspect_mock.return_value = ('archive', self.target, 'CUSTOM')
        conn = RecordingConn(self.row,
                             can_create=getattr(self, 'can_create', True),
                             role_row=getattr(self, 'role_row', None),
                             login_can_create=getattr(
                                 self, 'login_can_create', True))
        manager = MagicMock(version=170000, use_ssh_tunnel=0, db='maint_x',
                            connections={})
        server = MagicMock(host='localhost', port=5432, username='postgres',
                           maintenance_db='other')
        data = dict(file='rel/x.dump', format='custom',
                    database=self.target,
                    replace=getattr(self, 'replace', False),
                    confirmed_oid=getattr(self, 'confirmed', None),
                    role=getattr(self, 'role', None))

        with self.app.test_request_context():
            error, plan = _validate_new_database_job(
                data, '/some/file', server, manager, conn, MagicMock())

        if hasattr(self, 'reason'):
            self.assertIsNone(plan)
            self.assertEqual(error.status_code,
                             getattr(self, 'status', 409))
            self.assertEqual(json.loads(error.data)['data']['reason'],
                             self.reason)
            close_mock.assert_called_once_with(FAKE_FD)
        else:
            self.assertIsNone(error)
            close_mock.assert_not_called()
            self.assertEqual(plan['fd'], FAKE_FD)
            self.assertEqual(plan['path'], nd.PATH_CREATE)
            self.assertIsNone(plan['drop_oid'])
            args = plan['args']
            self.assertEqual(conninfo_to_dict(
                args[args.index('--dbname') + 1])['dbname'], 'maint_x')


class CheckCreatePrivilegeTestCase(BaseTestGenerator):
    """Creating the target needs CREATEDB or superuser, checked before
    anything is dropped."""

    scenarios = [
        ('A role that can create passes', dict(value=True)),
        ('A role that cannot create is refused', dict(value=False)),
        ('A role missing from pg_roles is refused', dict(value=None)),
        ('The utility login can be checked instead', dict(
            value=True, user='session_user')),
    ]

    user = 'current_user'

    def runTest(self):
        conn = RecordingConn(can_create=self.value,
                             login_can_create=self.value)
        with self.app.test_request_context():
            if self.value:
                self.assertIsNone(
                    nd.check_create_privilege(conn, NAME, self.user))
            else:
                with self.assertRaises(nd.Refusal) as ctx:
                    nd.check_create_privilege(conn, NAME, self.user)
                self.assertEqual(ctx.exception.reason, 'privilege')
                self.assertEqual(ctx.exception.status, 403)
                self.assertIn(NAME, ctx.exception.message)
        sql, params = conn.calls[0]
        self.assertIn('rolsuper', sql)
        self.assertIn('rolname = ' + self.user, sql)


class CheckRestoreRoleTestCase(BaseTestGenerator):
    """pg_restore --role runs as that role, so it must exist, be one the
    login role can SET ROLE to, and, when pg_restore creates the
    database, be able to create it."""

    scenarios = [
        ('No role is not checked', dict(
            role=None, path=nd.PATH_CREATE, queried=False)),
        ('A missing role is refused', dict(
            role='r', path=nd.PATH_PRECREATE, role_row=None,
            reason='role')),
        ('A role we are not a member of is refused', dict(
            role='r', path=nd.PATH_PRECREATE,
            role_row=dict(member=False, can_create=True), reason='role')),
        ('A role without CREATEDB is refused when pg_restore creates', dict(
            role='r', path=nd.PATH_CREATE,
            role_row=dict(member=True, can_create=False),
            reason='privilege')),
        ('A role without CREATEDB is fine when pgAdmin creates', dict(
            role='r', path=nd.PATH_PRECREATE,
            role_row=dict(member=True, can_create=False, can_own=True))),
        ('A role the server Role cannot make owner is refused', dict(
            role='r', path=nd.PATH_PRECREATE,
            role_row=dict(member=True, can_create=True, can_own=False),
            reason='role')),
        ('Ownership is not needed when pg_restore creates', dict(
            role='r', path=nd.PATH_CREATE,
            role_row=dict(member=True, can_create=True, can_own=False))),
        ('A member role with CREATEDB passes', dict(
            role='r', path=nd.PATH_CREATE,
            role_row=dict(member=True, can_create=True))),
        # PostgreSQL 16 lets a membership be granted WITH SET FALSE.
        ('PostgreSQL 16 checks the SET privilege', dict(
            role='r', path=nd.PATH_CREATE, version=160000,
            role_row=dict(member=True, can_create=True), privilege='SET')),
        ('PostgreSQL 15 checks membership', dict(
            role='r', path=nd.PATH_CREATE, version=150000,
            role_row=dict(member=True, can_create=True),
            privilege='MEMBER')),
    ]

    version = 170000
    privilege = 'SET'

    def runTest(self):
        conn = RecordingConn(role_row=getattr(self, 'role_row', None))
        with self.app.test_request_context():
            if hasattr(self, 'reason'):
                with self.assertRaises(nd.Refusal) as ctx:
                    nd.check_restore_role(conn, NAME, self.role, self.path,
                                          self.version)
                self.assertEqual(ctx.exception.reason, self.reason)
                self.assertEqual(ctx.exception.status, 403)
                self.assertIn(self.role, ctx.exception.message)
            else:
                self.assertIsNone(
                    nd.check_restore_role(conn, NAME, self.role, self.path,
                                          self.version))
        if getattr(self, 'queried', True):
            sql, params = conn.calls[0]
            self.assertEqual(params, {'role': self.role})
            self.assertIn("'{0}'".format(self.privilege), sql)
            # pg_restore runs SET ROLE from its login, not the server Role.
            self.assertIn('pg_has_role(session_user', sql)
            self.assertIn('pg_has_role(current_user', sql)
        else:
            self.assertEqual(conn.calls, [])


class CountOtherSessionsTestCase(BaseTestGenerator):
    """Every backend but autovacuum blocks a replace: DROP DATABASE stops
    autovacuum workers itself and fails on any other."""

    scenarios = [
        ('Without a tree connection', dict(exclude=None)),
        ('With a tree connection', dict(exclude=4242)),
    ]

    def runTest(self):
        conn = RecordingConn(sessions=3)
        self.assertEqual(
            nd.count_other_sessions(conn, OID, self.exclude), 3)
        sql, params = conn.calls[0]
        # Other users' backend_type is NULL to a role without
        # pg_read_all_stats; they must still count.
        self.assertIn(
            "backend_type IS DISTINCT FROM 'autovacuum worker'", sql)
        self.assertNotIn('client backend', sql)
        self.assertIn('pg_catalog.pg_backend_pid()', sql)
        self.assertEqual(params['oid'], OID)
        self.assertEqual(params.get('exclude'), self.exclude)


FIXTURES = os.path.join(os.path.dirname(__file__), 'plain_fixtures')


class PhaseOneFileAndOptionsTestCase(BaseTestGenerator):
    """Options pg_restore rejects and plain files that change databases
    are refused before any catalog query, so before any DROP or CREATE."""

    scenarios = [
        ('Two jobs on a tar archive', dict(
            inspect=('archive', 'app', 'TAR'), options=dict(no_of_jobs=2),
            reason='options')),
        ('Jobs with a single transaction under a new name', dict(
            inspect=('archive', 'other', 'CUSTOM'),
            options=dict(no_of_jobs=2, single_transaction=True),
            reason='options')),
        ('Data section alone', dict(
            inspect=('archive', 'app', 'CUSTOM'), options=dict(data=True),
            reason='options')),
        ('A plain dump made with CREATE DATABASE and clean', dict(
            inspect=('plain', None, None), fixture='create_clean.sql',
            reason='plain_database')),
        ('A plain pg_dumpall file', dict(
            inspect=('plain', None, None), fixture='dumpall.sql',
            reason='plain_database')),
        ('An ordinary plain dump goes on to the target checks', dict(
            inspect=('plain', None, None), fixture='plain.sql')),
    ]

    def runTest(self):
        fixture = getattr(self, 'fixture', 'plain.sql')
        path = os.path.join(FIXTURES, fixture)
        fd = os.open(path, os.O_RDONLY)
        # Windows has no os.pread, and never hands over a descriptor.
        opened = ('/dev/fd/{0}'.format(fd), fd, None) \
            if hasattr(os, 'pread') else (path, None, None)
        conn = RecordingConn(dict(oid=OID, datistemplate=False))
        manager = MagicMock(version=170000, use_ssh_tunnel=0, db='postgres',
                            connections={})
        server = MagicMock(host='localhost', port=5432, username='postgres')
        data = dict(file='rel/x.dump', format='custom', database='app',
                    replace=True, confirmed_oid=OID,
                    **getattr(self, 'options', {}))
        try:
            with patch_close(fd) as close_mock, \
                    patch(RESTORE + 'open_utility_file_or_error',
                          return_value=opened), \
                    patch(RESTORE + 'does_utility_exist',
                          return_value=None), \
                    patch(RESTORE + 'inspect_archive',
                          return_value=self.inspect), \
                    patch(RESTORE + 'config.SERVER_MODE', False), \
                    self.app.test_request_context():
                error, plan = _validate_new_database_job(
                    data, '/some/file', server, manager, conn, MagicMock())
        finally:
            os.close(fd)

        if hasattr(self, 'reason'):
            self.assertIsNone(plan)
            self.assertEqual(error.status_code, 400)
            result = json.loads(error.data)
            self.assertEqual(result['data']['reason'], self.reason)
            self.assertNotIn(FIXTURES, result['errormsg'])
            self.assertEqual(conn.calls, [])
            if opened[1] is not None:
                close_mock.assert_called_once_with(fd)
        else:
            self.assertIsNone(error)
            self.assertEqual(plan['data']['format'], 'plain')
            self.assertEqual(plan['drop_oid'], OID)


class LoginInheritsOwnerTestCase(BaseTestGenerator):
    """A database pgAdmin creates owned by current_user is refused, before
    any drop, when the utility's login cannot use that role."""

    scenarios = [
        ('A login that inherits passes', dict(inherits=True)),
        ('A login that does not inherit is refused', dict(inherits=False)),
        ('A NULL result is refused', dict(inherits=None)),
    ]

    def runTest(self):
        conn = RecordingConn(login_inherits=self.inherits)
        with self.app.test_request_context():
            if self.inherits:
                self.assertIsNone(nd.check_login_inherits_owner(conn, NAME))
            else:
                with self.assertRaises(nd.Refusal) as ctx:
                    nd.check_login_inherits_owner(conn, NAME)
                self.assertEqual(ctx.exception.reason, 'role')
                self.assertEqual(ctx.exception.status, 403)
                self.assertIn(NAME, ctx.exception.message)
        self.assertIn(INHERIT_SQL, conn.calls[0][0])


class PhaseOneLoginInheritsOwnerTestCase(BaseTestGenerator):
    """Phase 1 checks the login only when pgAdmin creates the database
    with no restore Role name to own it."""

    scenarios = [
        ('A replace from a plain file is refused before the drop', dict(
            inspect=('plain', None, None), fixture='plain.sql',
            refused=True)),
        ('A replace from an archive under a new name is refused', dict(
            inspect=('archive', 'other', 'CUSTOM'), refused=True)),
        # psql runs without --role, so a Role name does not own the database.
        ('A plain file with a Role name is still checked', dict(
            inspect=('plain', None, None), fixture='plain.sql', role='r',
            refused=True)),
        ('A plain file is checked and passes when the login inherits',
         dict(inspect=('plain', None, None), fixture='plain.sql',
              inherits=True, checked=True)),
        ('A Role name owns the database, so the login is not checked',
         dict(inspect=('archive', 'other', 'CUSTOM'), role='r',
              role_row=dict(member=True, can_create=True, can_own=True))),
        ('pg_restore creating the database is not checked', dict(
            inspect=('archive', 'app', 'CUSTOM'))),
    ]

    inherits = False
    refused = False
    checked = False

    def runTest(self):
        path = os.path.join(FIXTURES, getattr(self, 'fixture', 'plain.sql'))
        fd = os.open(path, os.O_RDONLY)
        opened = ('/dev/fd/{0}'.format(fd), fd, None) \
            if hasattr(os, 'pread') else (path, None, None)
        conn = RecordingConn(dict(oid=OID, datistemplate=False),
                             role_row=getattr(self, 'role_row', None),
                             login_inherits=self.inherits)
        manager = MagicMock(version=170000, use_ssh_tunnel=0, db='postgres',
                            connections={})
        server = MagicMock(host='localhost', port=5432, username='postgres')
        data = dict(file='rel/x.dump', format='custom', database='app',
                    replace=True, confirmed_oid=OID,
                    role=getattr(self, 'role', None))
        try:
            with patch_close(fd), \
                    patch(RESTORE + 'open_utility_file_or_error',
                          return_value=opened), \
                    patch(RESTORE + 'does_utility_exist',
                          return_value=None), \
                    patch(RESTORE + 'inspect_archive',
                          return_value=self.inspect), \
                    patch(RESTORE + 'config.SERVER_MODE', False), \
                    self.app.test_request_context():
                error, plan = _validate_new_database_job(
                    data, '/some/file', server, manager, conn, MagicMock())
        finally:
            os.close(fd)

        queried = any(INHERIT_SQL in sql for sql, _ in conn.calls)
        self.assertEqual(queried, self.refused or self.checked)
        if self.refused:
            self.assertIsNone(plan)
            self.assertEqual(error.status_code, 403)
            self.assertEqual(json.loads(error.data)['data']['reason'],
                             'role')
        else:
            self.assertIsNone(error)
            self.assertEqual(plan['drop_oid'], OID)


class InspectUnexpectedErrorTestCase(BaseTestGenerator):
    """An unexpected error while inspecting still closes the file."""

    scenarios = [
        ('An unexpected inspection error closes the fd and propagates',
         dict()),
    ]

    @patch_close(FAKE_FD)
    @patch(RESTORE + 'open_utility_file_or_error',
           return_value=(FAKE_PATH, FAKE_FD, None))
    @patch(RESTORE + 'does_utility_exist', return_value=None)
    @patch(RESTORE + 'inspect_archive', side_effect=ValueError('odd'))
    def runTest(self, inspect_mock, exists_mock, open_mock, close_mock):
        with self.app.test_request_context(), \
                self.assertRaises(ValueError):
            _open_and_inspect(dict(file='rel/x.dump'), '/some/file',
                              MagicMock())
        close_mock.assert_called_once_with(FAKE_FD)


class NewDatabaseJobEndpointTestCase(BaseTestGenerator):
    """The job endpoint checks everything before acting, using its own
    reading of the file."""

    scenarios = [
        ('The file decides the path, not the client', dict(
            kind='path', expected_status=200)),
        ('A missing utility is reported before any lookup', dict(
            kind='utility', expected_status=200)),
        ('A file that fails to open is reported before any lookup', dict(
            kind='open', expected_status=400)),
        ('An archive of the maintenance database is protected', dict(
            kind='maintenance', expected_status=409)),
    ]

    @patch(RESTORE + 'BatchProcess', side_effect=AssertionError('started'))
    @patch(RESTORE + 'open_utility_file_or_error')
    @patch(RESTORE + 'filename_with_file_manager_path')
    @patch(RESTORE + 'does_utility_exist')
    @patch(RESTORE + 'inspect_archive')
    def runTest(self, inspect_mock, exists_mock, resolve_mock, open_mock,
                process_mock):
        maintenance = self.server['db']
        target = 'restore_t4_{0}'.format(secrets.token_hex(4))
        if self.kind == 'maintenance':
            target = maintenance
        inspect_mock.return_value = ('archive', target, 'CUSTOM')
        exists_mock.return_value = \
            'pg_restore is gone' if self.kind == 'utility' else None
        resolve_mock.return_value = '/some/file'
        open_mock.return_value = \
            (None, None, bad_request(errormsg='cannot open')) \
            if self.kind == 'open' else ('/some/file', None, None)

        if self.kind == 'path':
            process_mock.side_effect = None
            process_mock.return_value.id = 1
            process_mock.return_value.desc.message = 'started'

        server_id = self.server_information['server_id']
        server_utils.connect_server(self, server_id)
        body = dict(file='rel/x.dump', format='plain', database=target,
                    target_mode='new_database', archive_dbname='x',
                    replace=True, confirmed_oid=None)

        with patch(RESTORE + 'new_database.lookup_target',
                   wraps=nd.lookup_target) as lookup_mock, \
                patch(RESTORE + 'choose_path',
                      wraps=nd.choose_path) as path_mock, \
                patch(RESTORE + 'use_restore_utility',
                      wraps=use_restore_utility) as util_mock:
            response = self.tester.post(
                JOB_URL.format(server_id), data=json.dumps(body),
                content_type='html/json')

        self.assertEqual(response.status_code, self.expected_status)
        result = json.loads(response.data.decode('utf-8'))

        if self.kind == 'path':
            path_mock.assert_called_once_with('archive', target, target)
            util_mock.assert_called_once()
            self.assertTrue(
                util_mock.call_args.args[0]['include_create_database'])
            process_mock.assert_called_once()
            self.assertEqual(result['data']['job_id'], 1)
            return

        self.assertEqual(result['success'], 0)
        process_mock.assert_not_called()
        if self.kind in ('utility', 'open'):
            lookup_mock.assert_not_called()
        else:
            self.assertEqual(result['data']['reason'], 'protected')
            self.assertIn(maintenance, result['errormsg'])


class NewDatabaseJobExistingTargetTestCase(BaseTestGenerator):
    """Against a real database: refusals, confirmation, the tree
    connection, and that only a confirmed idle target reaches the (mocked)
    drop."""

    scenarios = [
        ('Existing target goes through every check', dict()),
    ]

    def setUp(self):
        self.server_id = self.server_information['server_id']
        self.db_name = 'restore t4 naïve {0}'.format(secrets.token_hex(4))
        self.did = utils.create_database(self.server, self.db_name)
        self.extra = None

    def _post(self, drops=False, **kwargs):
        body = dict(file='rel/x.dump', format='custom',
                    database=self.db_name, target_mode='new_database',
                    replace=False, confirmed_oid=None)
        body.update(kwargs)
        with patch(RESTORE + 'filename_with_file_manager_path',
                   return_value='/some/file'), \
                patch(RESTORE + 'open_utility_file_or_error',
                      return_value=('/some/file', None, None)), \
                patch(RESTORE + 'does_utility_exist', return_value=None), \
                patch(RESTORE + 'inspect_archive',
                      return_value=('archive', self.db_name, 'CUSTOM')), \
                patch(RESTORE + 'drop_target') as drop_mock, \
                patch(RESTORE + 'BatchProcess') as process_mock:
            process_mock.return_value.id = 1
            process_mock.return_value.desc.message = 'started'
            response = self.tester.post(
                JOB_URL.format(self.server_id), data=json.dumps(body),
                content_type='html/json')
        if drops:
            drop_mock.assert_called_once()
            self.assertEqual(drop_mock.call_args.args[2:],
                             (self.did, self.db_name))
            process_mock.assert_called_once()
        else:
            drop_mock.assert_not_called()
            process_mock.assert_not_called()
        return response.status_code, json.loads(response.data.decode('utf-8'))

    def runTest(self):
        server_utils.connect_server(self, self.server_id)

        status, result = self._post()
        self.assertEqual(status, 409)
        self.assertEqual(result['data']['reason'], 'exists')

        status, result = self._post(replace=True)
        self.assertEqual(status, 409)
        self.assertEqual(result['data']['reason'], 'needs_confirmation')
        self.assertEqual(result['data']['oid'], self.did)

        database_utils.connect_database(
            self, utils.SERVER_GROUP, self.server_id, self.did)
        status, result = self._post(drops=True, replace=True,
                                    confirmed_oid=self.did)
        self.assertEqual(status, 200)

        self.extra = utils.get_db_connection(
            self.db_name, self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'], self.server['sslmode'])
        status, result = self._post(replace=True, confirmed_oid=self.did)
        self.assertEqual(status, 409)
        self.assertEqual(result['data'],
                         {'reason': 'sessions', 'sessions': 1})

        connection = utils.get_db_connection(
            self.server['db'], self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'], self.server['sslmode'])
        cursor = connection.cursor()
        cursor.execute('SELECT oid FROM pg_catalog.pg_database '
                       'WHERE datname = %s', (self.db_name,))
        self.assertEqual(cursor.fetchone()[0], self.did)
        connection.close()

    def tearDown(self):
        if self.extra is not None:
            self.extra.close()
        database_utils.disconnect_database(self, self.server_id, self.did)
        connection = utils.get_db_connection(
            self.server['db'], self.server['username'],
            self.server['db_password'], self.server['host'],
            self.server['port'], self.server['sslmode'])
        utils.drop_database(connection, self.db_name)
