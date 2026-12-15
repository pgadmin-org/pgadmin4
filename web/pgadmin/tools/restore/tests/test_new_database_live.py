##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Phase 2 of restoring into a new database: drop, create and launch."""

import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
from unittest.mock import MagicMock, patch

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

import config
from pgadmin.browser.server_groups.servers.databases.tests import \
    utils as database_utils
from pgadmin.tools.restore import _new_database_job
from pgadmin.tools.restore.tests import FAKE_FD, FAKE_PATH, patch_close
from pgadmin.utils import server_utils, does_utility_exist
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils

OID = 16384
NAME = 'My "DB" naïve'
JOB_URL = '/restore/job/{0}'
RESTORE = 'pgadmin.tools.restore.'


class PhaseTwoConn:
    """A connection that answers lookups in turn and records statements,
    failing DROP or CREATE when asked to."""

    def __init__(self, events, lookups, drop=(True, None),
                 create=(True, None), role_row=None, login_inherits=True):
        self.events = events
        self.login_inherits = login_inherits
        self.lookups = list(lookups)
        self.role_row = role_row
        self.drop = drop
        self.create = create

    def execute_dict(self, query, params=None, **kwargs):
        self.events.append(('lookup', params))
        row = self.role_row if 'pg_has_role' in query \
            else self.lookups.pop(0)
        return True, {'rows': [row] if row else []}

    def execute_scalar(self, query, params=None, **kwargs):
        if 'rolcreatedb' in query:
            return True, True
        if 'pg_has_role(session_user, current_user' in query:
            return True, self.login_inherits
        self.events.append(('sql', query))
        if 'DROP DATABASE' in query:
            return self.drop
        if 'CREATE DATABASE' in query:
            return self.create
        return True, 0


class NewDatabasePhaseTwoTestCase(BaseTestGenerator):
    """What phase 2 runs, in what order, and what it reports."""

    scenarios = [
        ('Drop fails: its error is returned and nothing else runs', dict(
            archive='other', existing=True, drop=(False, 'drop refused'),
            status=410, text='drop refused', dropped=False,
            creates=False, launches=False)),
        ('Oid changed before the drop: confirm again, drop nothing', dict(
            archive=NAME, existing=True, later_oid=OID + 1, status=409,
            reason='needs_confirmation', drops=False, creates=False,
            launches=False)),
        ('Target gone before the drop: confirm again, drop nothing', dict(
            archive=NAME, existing=True, later_oid=None, status=409,
            reason='needs_confirmation', drops=False, creates=False,
            launches=False)),
        ('Launch fails after a drop: the error says it was dropped', dict(
            archive=NAME, existing=True, launch_error='no process',
            status=410, text='no process', dropped=True, creates=False,
            launches=True)),
        ('Create fails after a drop: the error says it was dropped', dict(
            archive='other', existing=True, create=(False, 'no create'),
            status=410, text='no create', dropped=True, creates=True,
            launches=False)),
        ('A Role name the login cannot SET ROLE to drops nothing', dict(
            archive=NAME, existing=True, role='r',
            role_row=dict(member=False, can_create=True), status=403,
            reason='role', drops=False, creates=False, launches=False)),
        ('A login that does not inherit the server Role drops nothing',
         dict(archive='other', existing=True, login_inherits=False,
              status=403, reason='role', drops=False, creates=False,
              launches=False)),
        ('Path B with no existing target only launches', dict(
            archive=NAME, existing=False, status=200, drops=False,
            creates=False, launches=True)),
        ('Path A replaces: drop, then create, then launch', dict(
            archive='other', existing=True, status=200, creates=True,
            launches=True)),
        ('Path A with a Role creates the database owned by it', dict(
            archive='other', existing=True, role='r',
            role_row=dict(member=True, can_create=False, can_own=True),
            status=200, creates=True, launches=True, owner='r')),
    ]

    @patch_close(FAKE_FD)
    @patch(RESTORE + 'does_utility_exist', return_value=None)
    @patch(RESTORE + '_open_and_inspect')
    @patch(RESTORE + 'BatchProcess')
    def runTest(self, process_mock, inspect_mock, exists_mock, close_mock):
        events = []
        inspect_mock.return_value = \
            None, ('archive', self.archive, 'CUSTOM'), FAKE_PATH, FAKE_FD
        row = dict(oid=OID, datistemplate=False)
        later_oid = getattr(self, 'later_oid', OID)
        later = dict(oid=later_oid, datistemplate=False) \
            if later_oid else None
        conn = PhaseTwoConn(
            events, [row if self.existing else None, later],
            drop=getattr(self, 'drop', (True, None)),
            create=getattr(self, 'create', (True, None)),
            role_row=getattr(self, 'role_row', None),
            login_inherits=getattr(self, 'login_inherits', True))
        manager = MagicMock(version=170000, use_ssh_tunnel=0, db='postgres',
                            connections={}, db_info={OID: {}, 1: {}})
        manager.utility.return_value = '/bin/pg_restore'
        manager.release.side_effect = \
            lambda **kw: events.append(('release', kw)) or False
        process_mock.return_value.id = 5
        process_mock.return_value.desc.message = 'started'
        if hasattr(self, 'launch_error'):
            process_mock.return_value.start.side_effect = \
                RuntimeError(self.launch_error)
        server = MagicMock(id=1, host='localhost', port=5432,
                           username='postgres')
        data = dict(file='rel/x.dump', format='custom', database=NAME,
                    target_mode='new_database', replace=True,
                    confirmed_oid=OID, role=getattr(self, 'role', None))

        with self.app.test_request_context():
            response = _new_database_job(
                data, '/some/file', server, manager, conn, MagicMock())

        self.assertEqual(response.status_code, self.status)
        result = json.loads(response.data.decode('utf-8'))
        close_mock.assert_called_once_with(FAKE_FD)
        statements = [e[1] for e in events if e[0] == 'sql']
        dropped_ok = self.existing and getattr(self, 'drops', True) and \
            getattr(self, 'drop', (True,))[0]
        self.assertEqual(OID not in manager.db_info, bool(dropped_ok))
        self.assertIn(1, manager.db_info)
        drops = [s for s in statements if 'DROP DATABASE' in s]
        creates = [s for s in statements if 'CREATE DATABASE' in s]

        if hasattr(self, 'reason'):
            self.assertEqual(result['data']['reason'], self.reason)
        if hasattr(self, 'text'):
            self.assertIn(self.text, result['errormsg'])
        if getattr(self, 'dropped', None) is not None:
            self.assertEqual(
                'The original database "{0}" has been dropped.'.format(NAME)
                in result['errormsg'], self.dropped)

        if getattr(self, 'drops', self.existing):
            self.assertEqual(len(drops), 1)
            self.assertNotIn('FORCE', drops[0])
            self.assertIn('"My ""DB"" naïve"', drops[0])
            kinds = [e[0] for e in events]
            # The second lookup and the release come right before DROP.
            drop_at = events.index(('sql', drops[0]))
            self.assertEqual(kinds[drop_at - 2:drop_at],
                             ['lookup', 'release'])
            self.assertEqual(events[drop_at - 1][1], {'database': NAME})
        else:
            self.assertEqual(drops, [])
            self.assertNotIn('release', [e[0] for e in events])

        if self.creates:
            self.assertEqual(len(creates), 1)
            self.assertIn('TEMPLATE = template0', creates[0])
            self.assertIn('IS_TEMPLATE = False', creates[0])
            owner = getattr(self, 'owner', None)
            if owner:
                self.assertIn('OWNER = {0}'.format(owner), creates[0])
            else:
                self.assertNotIn('OWNER', creates[0])
            if drops:
                self.assertGreater(statements.index(creates[0]),
                                   statements.index(drops[0]))
        else:
            self.assertEqual(creates, [])

        if not self.launches:
            process_mock.assert_not_called()
            return
        process_mock.assert_called_once()
        self.assertEqual(
            process_mock.call_args.kwargs['desc'].database, NAME)
        start = process_mock.return_value.start.call_args.kwargs
        self.assertEqual(start['args'][-1], FAKE_PATH)
        self.assertEqual(start['pass_fds'], (FAKE_FD,))
        self.assertEqual(
            process_mock.call_args.kwargs['args'][-1], '/some/file')
        if self.status == 200:
            self.assertEqual(result['data']['job_id'], 5)


class NewDatabaseRoundTripTestCase(BaseTestGenerator):
    """Real dumps restored through the endpoint into new databases."""

    scenarios = [
        ('Path B restores the archive with its database settings', dict(
            kind='path_b', dump_format='c')),
        ('Path A restores the archive into a new name', dict(
            kind='path_a', dump_format='c')),
        ('Replace drops the old target after confirmation', dict(
            kind='replace', dump_format='c')),
        ('Another session blocks a replace', dict(
            kind='sessions', dump_format='c')),
        ('A plain dump restores into a new database', dict(
            kind='plain', dump_format='p')),
        ('Two jobs on a tar archive are refused before the drop', dict(
            kind='tar_jobs', dump_format='t')),
        ('A plain dump made with CREATE DATABASE is refused', dict(
            kind='plain_create', dump_format='p', dump_args=['-C', '-c'])),
    ]

    def setUp(self):
        self.created = []
        self.extra = None
        self.tmpdir = None
        if config.SERVER_MODE:
            self.skipTest('The dump is passed by absolute path, which '
                          'server mode does not accept.')
        paths = self.server.get('default_binary_paths') or {}
        bin_dir = paths.get(self.server['type'])
        if not bin_dir:
            self.skipTest('default_binary_paths is not set for the server')
        self.bin_dir = bin_dir
        for utility in ('pg_dump', 'pg_restore', 'psql'):
            message = does_utility_exist(os.path.join(bin_dir, utility))
            if message is not None:
                self.skipTest(message)

        # A cleanup runs even when setUp fails part way.
        self.addCleanup(self._clean_up)
        self.suffix = secrets.token_hex(4)
        self.tmpdir = tempfile.mkdtemp()
        self.source = 'rt "src" ü {0}'.format(self.suffix)
        self._create(self.source)
        self._run(self.server['db'], sql.SQL(
            "COMMENT ON DATABASE {0} IS 'rt comment'").format(
            sql.Identifier(self.source)))
        self._run(self.server['db'], sql.SQL(
            "ALTER DATABASE {0} SET work_mem = '8MB'").format(
            sql.Identifier(self.source)))
        self._run(self.source, sql.SQL(
            'CREATE TABLE new_marker (x int); '
            'INSERT INTO new_marker VALUES (1)'))
        self.dump = os.path.join(self.tmpdir, 'rt.dump')
        subprocess.run(
            [os.path.join(bin_dir, 'pg_dump'), '-F', self.dump_format,
             *getattr(self, 'dump_args', []),
             '-f', self.dump, '--dbname', self._conninfo(self.source)],
            check=True, capture_output=True,
            env={**os.environ, 'PGPASSWORD': self.server['db_password']})

    def _conninfo(self, dbname):
        return make_conninfo(
            dbname=dbname, user=self.server['username'],
            host=self.server['host'], port=self.server['port'],
            sslmode=self.server['sslmode'])

    def _connect(self, dbname):
        return psycopg.connect(
            self._conninfo(dbname), password=self.server['db_password'],
            autocommit=True)

    def _run(self, dbname, query, params=None):
        with self._connect(dbname) as connection:
            cursor = connection.execute(query, params)
            return cursor.fetchall() if cursor.description else None

    def _create(self, name):
        self.created.append(name)
        self._run(self.server['db'], sql.SQL(
            'CREATE DATABASE {0} TEMPLATE template0').format(
            sql.Identifier(name)))

    def _oid(self, name):
        rows = self._run(self.server['db'], 'SELECT oid FROM '
                         'pg_catalog.pg_database WHERE datname = %s',
                         (name,))
        return rows[0][0] if rows else None

    def _post(self, target, **kwargs):
        body = dict(file=self.dump, format='custom', database=target,
                    target_mode='new_database', replace=False,
                    confirmed_oid=None)
        body.update(kwargs)
        response = self.tester.post(
            JOB_URL.format(self.server_id), data=json.dumps(body),
            content_type='html/json')
        return response.status_code, json.loads(response.data.decode('utf-8'))

    def _wait(self, job_id):
        process = None
        for _ in range(120):
            response = self.tester.get('/misc/bgprocess/?_={0}'.format(
                secrets.choice(range(1, 9999999))))
            self.assertEqual(response.status_code, 200)
            process = next((p for p in json.loads(response.data.decode(
                'utf-8')) if p['id'] == job_id), None)
            if process and process.get('exit_code') is not None:
                break
            time.sleep(0.5)
        self.tester.put('/misc/bgprocess/{0}'.format(job_id))
        self.assertIsNotNone(process)
        self.assertEqual(process.get('exit_code'), 0, process)

    def _restore(self, target, **kwargs):
        if target not in self.created:
            self.created.append(target)
        status, result = self._post(target, **kwargs)
        self.assertEqual(status, 200, result)
        self._wait(result['data']['job_id'])

    def _tables(self, name):
        return {r[0] for r in self._run(
            name, "SELECT tablename FROM pg_catalog.pg_tables "
            "WHERE schemaname = 'public'")}

    def runTest(self):
        self.server_id = self.server_information['server_id']
        server_utils.connect_server(self, self.server_id)
        getattr(self, '_test_' + self.kind)()

    def _test_path_b(self):
        self._run(self.server['db'], sql.SQL('DROP DATABASE {0}').format(
            sql.Identifier(self.source)))
        self._restore(self.source)
        rows = self._run(
            self.server['db'],
            "SELECT pg_catalog.shobj_description(d.oid, 'pg_database'), "
            "s.setconfig FROM pg_catalog.pg_database d "
            "LEFT JOIN pg_catalog.pg_db_role_setting s "
            "ON s.setdatabase = d.oid AND s.setrole = 0 "
            "WHERE d.datname = %s", (self.source,))
        self.assertEqual(rows, [('rt comment', ['work_mem=8MB'])])
        self.assertEqual(self._run(
            self.source, 'SELECT x FROM new_marker'), [(1,)])

    def _test_path_a(self):
        target = 'rt_copy_{0}'.format(self.suffix)
        self._restore(target)
        self.assertEqual(self._run(
            target, 'SELECT x FROM new_marker'), [(1,)])

    def _create_old_target(self):
        target = 'rt_rep_{0}'.format(self.suffix)
        self._create(target)
        self._run(target, 'CREATE TABLE old_marker (x int)')
        return target

    def _test_replace(self):
        target = self._create_old_target()
        old_oid = self._oid(target)
        status, result = self._post(target, replace=True)
        self.assertEqual(status, 409)
        self.assertEqual(result['data'],
                         {'reason': 'needs_confirmation', 'oid': old_oid})
        # The user's own Object Explorer connection must not block the drop.
        database_utils.connect_database(
            self, utils.SERVER_GROUP, self.server_id, old_oid)
        self._restore(target, replace=True,
                      confirmed_oid=result['data']['oid'])
        self.assertNotEqual(self._oid(target), old_oid)
        self.assertEqual(self._tables(target), {'new_marker'})

    def _test_sessions(self):
        target = self._create_old_target()
        oid = self._oid(target)
        self.extra = self._connect(target)
        status, result = self._post(target, replace=True, confirmed_oid=oid)
        self.assertEqual(status, 409)
        self.assertEqual(result['data'], {'reason': 'sessions', 'sessions': 1})
        self.assertEqual(self._oid(target), oid)
        self.assertEqual(self._tables(target), {'old_marker'})

    def _test_plain(self):
        target = 'rt_plain_{0}'.format(self.suffix)
        self._restore(target)
        self.assertEqual(self._run(
            target, 'SELECT x FROM new_marker'), [(1,)])

    def _test_tar_jobs(self):
        target = self._create_old_target()
        oid = self._oid(target)
        status, result = self._post(target, replace=True, confirmed_oid=oid,
                                    no_of_jobs=2)
        self.assertEqual(status, 400)
        self.assertEqual(result['data'], {'reason': 'options'})
        self.assertEqual(self._oid(target), oid)
        self.assertEqual(self._tables(target), {'old_marker'})

    def _test_plain_create(self):
        target = 'rt_plain_c_{0}'.format(self.suffix)
        self.created.append(target)
        source_oid = self._oid(self.source)
        status, result = self._post(target)
        self.assertEqual(status, 400)
        self.assertEqual(result['data'], {'reason': 'plain_database'})
        self.assertNotIn(self.tmpdir, result['errormsg'])
        self.assertIsNone(self._oid(target))
        self.assertEqual(self._oid(self.source), source_oid)

    def _clean_up(self):
        if self.extra is not None:
            self.extra.close()
        for name in self.created:
            self._run(self.server['db'], sql.SQL(
                'DROP DATABASE IF EXISTS {0} WITH (FORCE)').format(
                sql.Identifier(name)))
        if self.tmpdir:
            shutil.rmtree(self.tmpdir, ignore_errors=True)
