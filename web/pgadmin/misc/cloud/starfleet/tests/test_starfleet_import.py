##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for importing pgEdge Starfleet databases and branches."""

import copy
import json
import logging
import unittest
import uuid
from unittest.mock import patch

from pgadmin.utils.constants import INTERNAL
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils

IP = '203.0.113.7'
SECRET = 'very-secret-generated-pw'
DB = '/managed/v1/databases/db-1'
DB2 = '/managed/v1/databases/db-2'
BRANCH = '/managed/v1/databases/db-1/branches/br-1'
OPEN = {'rules': [{'cidr': '0.0.0.0/0', 'label': 'all'}]}
OFFICE = {'cidr': '198.51.100.0/24', 'label': 'office'}
CLOSED = {'rules': [OFFICE], 'state': 'restricted'}
HOST = 'sf-import-{}.example.com'


class _SkipServerSetUpMixin:
    def setUp(self):
        unittest.TestCase.setUp(self)


def _detail(n, allowlist=OPEN, name='db one'):
    return {'id': 'x-{}'.format(n), 'name': 'name-{}'.format(n),
            'display_name': name, 'domain': HOST.format(n), 'port': 5432,
            'status': 'available', 'ip_allowlist': allowlist,
            'connection': {'host': HOST.format(n), 'port': 5432,
                           'database': 'appdb', 'username': 'admin_user',
                           'password': SECRET}}


class FakeClient:
    def __init__(self, details, errors=None, ip=IP):
        self.details = details
        self.errors = errors or {}
        self.ip = ip
        self.gets = []
        self.patches = []

    def get(self, path, params=None):
        self.gets.append((path, params))
        if path in self.errors:
            raise self.errors[path]
        if path == '/managed/v1/client-ip':
            return {'ip_address': self.ip}
        return copy.deepcopy(self.details[path])

    def patch(self, path, body):
        self.patches.append((path, body))
        return {}


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(self.format(record))


class TestStarfleetImport(_SkipServerSetUpMixin, BaseTestGenerator):
    scenarios = [('default', dict())]

    def runTest(self):
        self._setup_groups()
        try:
            self._test_import_database()
            self._test_reimport_updates()
            self._test_no_connection()
            self._test_role_mapping()
            self._test_add_my_ip()
            self._test_save_fails_after_allowlist()
            self._test_allowlist_full()
            self._test_ipv6_client()
            self._test_branch_allowlist_refused()
            self._test_password_not_saved_without_key()
            self._test_password_saved()
            self._test_partial_failure()
            self._test_token_expired()
            self._test_no_password_in_response()
            self._test_bad_requests()
        finally:
            self._teardown_groups()

    def _setup_groups(self):
        from pgadmin.model import db, ServerGroup
        with self.app.app_context():
            self.uid = ServerGroup.query.get(utils.SERVER_GROUP).user_id
            groups = [ServerGroup(user_id=self.uid, name=name)
                      for name in ('sf-import-a', 'sf-import-b')]
            db.session.add_all(groups)
            db.session.commit()
            self.gid, self.gid2 = [g.id for g in groups]

    def _teardown_groups(self):
        from pgadmin.model import db, ServerGroup
        self._clean()
        with self.app.app_context():
            ServerGroup.query.filter(
                ServerGroup.id.in_([self.gid, self.gid2])).delete()
            db.session.commit()

    def _servers(self):
        from pgadmin.model import Server
        with self.app.app_context():
            return [
                {'id': s.id, 'gid': s.servergroup_id, 'name': s.name,
                 'host': s.host, 'port': s.port,
                 'maintenance_db': s.maintenance_db,
                 'username': s.username, 'password': s.password,
                 'save_password': s.save_password,
                 'connection_params': dict(s.connection_params or {})}
                for s in Server.query.filter(
                    Server.user_id == self.uid,
                    Server.host.like('sf-import-%')).all()]

    def _clean(self):
        from pgadmin.model import db, Server
        with self.app.app_context():
            Server.query.filter(Server.user_id == self.uid,
                                Server.host.like('sf-import-%')).delete(
                synchronize_session=False)
            db.session.commit()

    def _post(self, client, items=None, crypt=(False, None), allow=True,
              **body):
        from pgadmin.misc.cloud import starfleet as sf
        from pgadmin.misc.cloud.starfleet import inventory
        data = {'gid': self.gid, 'role': 'admin',
                'items': [{'db_id': 'db-1', 'branch_id': None}]
                if items is None else items,
                'save_password': False, 'add_my_ip': False}
        data.update(body)
        with patch.object(sf, 'get_session_client', return_value=client), \
                patch.object(sf, 'allow_save_password',
                             return_value=allow), \
                patch.object(inventory, 'get_crypt_key',
                             return_value=crypt):
            resp = self.tester.post('/starfleet/import/',
                                    data=json.dumps(data),
                                    content_type='application/json')
        return resp.status_code, json.loads(resp.data.decode('utf-8'))

    def _results(self, client, **kw):
        status, body = self._post(client, **kw)
        self.assertEqual(status, 200, body)
        return body['data']['results']

    def _test_import_database(self):
        self._clean()
        result, = self._results(FakeClient({DB: _detail(1)}))
        self.assertEqual(result['outcome'], 'added')
        self.assertEqual(result['label'], 'db one')
        server, = self._servers()
        self.assertEqual(result['sid'], server['id'])
        self.assertEqual(
            (server['gid'], server['name'], server['host'], server['port'],
             server['maintenance_db'], server['username']),
            (self.gid, 'db one', HOST.format(1), 5432, 'appdb',
             'admin_user'))
        self.assertEqual(server['connection_params']['sslmode'], 'require')
        self.assertEqual(server['save_password'], 0)
        self.assertIsNone(server['password'])

    def _test_reimport_updates(self):
        self._clean()
        client = FakeClient({DB: _detail(1)})
        self._results(client)
        client.details[DB]['display_name'] = 'renamed'
        result, = self._results(client)
        self.assertEqual(result['outcome'], 'updated')
        server, = self._servers()
        # A name the user may have chosen is kept.
        self.assertEqual(server['name'], 'db one')
        # Found in another group: updated where it is, not moved.
        result, = self._results(client, gid=self.gid2)
        self.assertEqual(result['outcome'], 'updated')
        self.assertTrue(any('another server group' in m
                            for m in result['messages']))
        server, = self._servers()
        self.assertEqual(server['gid'], self.gid)

    def _test_no_connection(self):
        self._clean()
        creating = _detail(1)
        creating.update(status='creating', connection=None)
        no_role = _detail(2)
        del no_role['connection']
        results = self._results(
            FakeClient({DB: creating, DB2: no_role}), role='read_only',
            items=[{'db_id': 'db-1', 'branch_id': None},
                   {'db_id': 'db-2', 'branch_id': None}])
        self.assertEqual([r['outcome'] for r in results],
                         ['error', 'error'])
        self.assertIn('status is creating', results[0]['messages'][0])
        self.assertIn('Connect as role', results[1]['messages'][0])
        self.assertEqual(self._servers(), [])

    def _test_role_mapping(self):
        self._clean()
        client = FakeClient({DB: _detail(1)})
        self._results(client, role='read_only')
        self.assertIn((DB, {'user_type': 'application_read_only'}),
                      client.gets)

    def _test_add_my_ip(self):
        self._clean()
        client = FakeClient({DB: _detail(1, CLOSED)})
        # The same database twice is imported, and patched, once.
        results = self._results(
            client, add_my_ip=True,
            items=[{'db_id': 'db-1', 'branch_id': None}] * 2)
        self.assertEqual(len(results), 1)
        self.assertEqual(client.patches, [
            (DB, {'ip_allowlist': {'rules': [
                OFFICE, {'cidr': IP, 'label': 'pgAdmin'}]}})])
        self.assertEqual(results[0]['outcome'], 'added')
        self.assertTrue(any('takes effect once the database is available'
                            in m for m in results[0]['messages']))
        # Already admitted: nothing to change.
        client = FakeClient({DB: _detail(1)})
        self._results(client, add_my_ip=True)
        self.assertEqual(client.patches, [])

    def _test_save_fails_after_allowlist(self):
        from pgadmin.misc.cloud.starfleet import inventory
        self._clean()
        client = FakeClient({DB: _detail(1, CLOSED)})
        with patch.object(inventory, 'upsert_server',
                          side_effect=RuntimeError):
            result, = self._results(client, add_my_ip=True)
        self.assertEqual(result['outcome'], 'error')
        self.assertEqual(len(client.patches), 1)
        self.assertTrue(any('takes effect once the database is available'
                            in m for m in result['messages']))
        self.assertIn('Could not save the server.', result['messages'])
        self.assertEqual(self._servers(), [])

    def _test_allowlist_full(self):
        self._clean()
        rules = [{'cidr': '198.51.100.{}'.format(i)} for i in range(50)]
        client = FakeClient({DB: _detail(1, {'rules': rules})})
        result, = self._results(client, add_my_ip=True)
        self.assertEqual(client.patches, [])
        self.assertEqual(result['outcome'], 'added')
        self.assertTrue(any('The allowlist already has 50 rules' in m
                            for m in result['messages']))

    def _test_ipv6_client(self):
        self._clean()
        client = FakeClient({DB: _detail(1, CLOSED)}, ip='2001:db8::1')
        result, = self._results(client, add_my_ip=True)
        self.assertEqual(client.patches, [])
        self.assertTrue(any('IPv4' in m and 'pgEdge Starfleet' in m
                            for m in result['messages']))

    def _test_branch_allowlist_refused(self):
        self._clean()
        client = FakeClient({DB: _detail(1),
                             BRANCH: _detail(2, CLOSED, 'feature')})
        result, = self._results(
            client, add_my_ip=True,
            items=[{'db_id': 'db-1', 'branch_id': 'br-1'}])
        self.assertEqual(client.patches, [])
        self.assertEqual(result['outcome'], 'added')
        self.assertEqual(result['label'], 'db one › feature')
        self.assertTrue(any('recreate' in m and IP in m
                            for m in result['messages']))
        server, = self._servers()
        self.assertEqual(server['host'], HOST.format(2))

    def _test_password_not_saved_without_key(self):
        self._clean()
        result, = self._results(FakeClient({DB: _detail(1)}),
                                save_password=True)
        server, = self._servers()
        self.assertEqual(server['save_password'], 0)
        self.assertIsNone(server['password'])
        self.assertTrue(any('password was not saved' in m
                            for m in result['messages']))

    def _test_password_saved(self):
        self._clean()
        self._results(FakeClient({DB: _detail(1)}), save_password=True,
                      crypt=(True, 'test-crypt-key'))
        server, = self._servers()
        self.assertEqual(server['save_password'], 1)
        self.assertIsNotNone(server['password'])
        self.assertNotIn(SECRET.encode(), server['password'])
        # Importing again without saving leaves the saved password.
        self._results(FakeClient({DB: _detail(1)}))
        again, = self._servers()
        self.assertEqual((again['save_password'], again['password']),
                         (1, server['password']))
        # Saving passwords is disabled by policy: refused outright.
        status, _ = self._post(FakeClient({DB: _detail(1)}),
                               save_password=True, allow=False)
        self.assertEqual(status, 403)

    def _test_partial_failure(self):
        from pgacloud.utils.starfleet_api import StarfleetError
        self._clean()
        client = FakeClient({DB: _detail(1)},
                            {DB2: StarfleetError('not found', 404)})
        results = self._results(client, items=[
            {'db_id': 'db-1', 'branch_id': None},
            {'db_id': 'db-2', 'branch_id': None}])
        self.assertEqual([r['outcome'] for r in results],
                         ['added', 'error'])
        self.assertEqual(results[1]['messages'], ['not found'])
        self.assertIsNone(results[1]['sid'])
        self.assertEqual(len(self._servers()), 1)

    def _test_token_expired(self):
        from pgacloud.utils.starfleet_api import StarfleetError
        expired = StarfleetError('The pgEdge Starfleet session has '
                                 'expired.', 401)
        # On the very first GET, and on the first item's GET.
        for path in ('/managed/v1/client-ip', DB):
            self._clean()
            client = FakeClient({DB: _detail(1), DB2: _detail(2)},
                                {path: expired})
            status, body = self._post(client, add_my_ip=True, items=[
                {'db_id': 'db-1', 'branch_id': None},
                {'db_id': 'db-2', 'branch_id': None}])
            self.assertEqual(status, 401)
            self.assertIn('Sign in to pgEdge Starfleet again',
                          body['errormsg'])
            self.assertEqual(self._servers(), [])
            self.assertEqual(body['data']['results'], [])
            self.assertEqual(client.patches, [])
        # On the second item: the first stays saved and is reported.
        self._clean()
        client = FakeClient({DB: _detail(1)}, {DB2: expired})
        status, body = self._post(client, items=[
            {'db_id': 'db-1', 'branch_id': None},
            {'db_id': 'db-2', 'branch_id': None}])
        self.assertEqual(status, 401)
        self.assertIn('Sign in to pgEdge Starfleet again', body['errormsg'])
        server, = self._servers()
        result, = body['data']['results']
        self.assertEqual((result['db_id'], result['outcome'], result['sid']),
                         ('db-1', 'added', server['id']))

    def _test_no_password_in_response(self):
        from pgacloud.utils.starfleet_api import StarfleetError
        self._clean()
        handler = _ListHandler()
        loggers = [logging.getLogger(), self.app.logger]
        for logger in loggers:
            logger.addHandler(handler)
        try:
            client = FakeClient(
                {DB: _detail(1, CLOSED), BRANCH: _detail(2, CLOSED)},
                {DB2: StarfleetError('boom', 500)})
            client.patch = lambda *a: (_ for _ in ()).throw(
                StarfleetError('not available', 409))
            status, body = self._post(
                client, add_my_ip=True, save_password=True,
                crypt=(True, 'test-crypt-key'), items=[
                    {'db_id': 'db-1', 'branch_id': None},
                    {'db_id': 'db-1', 'branch_id': 'br-1'},
                    {'db_id': 'db-2', 'branch_id': None}])
        finally:
            for logger in loggers:
                logger.removeHandler(handler)
        self.assertEqual(status, 200)
        text = json.dumps(body) + '\n'.join(handler.lines)
        self.assertNotIn(SECRET, text)
        self.assertNotIn('password":', json.dumps(body))

    def _test_bad_requests(self):
        from pgadmin.model import db, ServerGroup, User
        client = FakeClient({DB: _detail(1)})
        item = {'db_id': 'db-1', 'branch_id': None}
        cases = [{'gid': 'x'}, {'gid': True}, {'gid': 999999},
                 {'role': 'superuser'}, {'items': []}, {'items': 'db-1'},
                 {'items': [item] * 201}, {'items': [{'db_id': '../x'}]},
                 {'items': [{'db_id': 'db-1', 'branch_id': 7}]},
                 {'items': [{'db_id': 'db-1', 'branch_id': 'a/b'}]},
                 {'save_password': 'yes'}, {'add_my_ip': 1}]
        with self.app.app_context():
            other = User(username='sf-import-{0}@example.com'.format(
                uuid.uuid4().hex[:8]), email=None, active=True,
                auth_source=INTERNAL, fs_uniquifier=uuid.uuid4().hex)
            db.session.add(other)
            db.session.commit()
            other_uid = other.id
            group = ServerGroup(user_id=other_uid, name='sf-import-x')
            db.session.add(group)
            db.session.commit()
            cases.append({'gid': group.id})
        try:
            for case in cases:
                status, _ = self._post(client, **case)
                self.assertEqual(status, 400, case)
        finally:
            with self.app.app_context():
                ServerGroup.query.filter_by(user_id=other_uid).delete()
                User.query.filter_by(id=other_uid).delete()
                db.session.commit()
        self.assertEqual(client.gets, [])
        status, _ = self._post(None)
        self.assertEqual(status, 401)
