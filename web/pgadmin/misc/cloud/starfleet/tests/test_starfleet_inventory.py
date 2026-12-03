##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for the pgEdge Starfleet inventory."""

import json
import unittest
from unittest.mock import patch

from pgadmin.utils.route import BaseTestGenerator

IP = '203.0.113.7'
OPEN = {'rules': [{'cidr': '0.0.0.0/0'}]}
SECRET = 'very-secret-generated-pw'


class _SkipServerSetUpMixin:
    def setUp(self):
        unittest.TestCase.setUp(self)


def _db(n, branch_count=0, allowlist=OPEN):
    return {'id': 'db-{}'.format(n), 'name': 'name-{}'.format(n),
            'display_name': 'DB {}'.format(n), 'domain': 'd{}.example.com'
            .format(n), 'port': 5432, 'status': 'available',
            'branch_count': branch_count, 'ip_allowlist': allowlist}


def _branch(n, allowlist=OPEN):
    return {'id': 'br-{}'.format(n), 'name': 'branch-{}'.format(n),
            'display_name': None, 'domain': 'b{}.example.com'.format(n),
            'port': 5432, 'status': 'available', 'ip_allowlist': allowlist}


class FakeClient:
    def __init__(self, databases, branches=None):
        self.databases = databases
        self.branches = branches or {}
        self.gets = []

    def get(self, path, params=None):
        self.gets.append((path, params))
        if path == '/managed/v1/client-ip':
            return {'ip_address': IP}
        if path == '/managed/v1/databases':
            offset, limit = params['offset'], params['limit']
            return self.databases[offset:offset + limit]
        db_id = path.split('/')[4]
        offset, limit = params['offset'], params['limit']
        return self.branches[db_id][offset:offset + limit]


class TestStarfleetInventory(_SkipServerSetUpMixin, BaseTestGenerator):
    scenarios = [('default', dict())]

    def runTest(self):
        self._test_reachability()
        self._test_branches_follow_database()
        self._test_paging()
        self._test_branch_unreachable_flag()
        self._test_no_secrets()

    def _test_reachability(self):
        from pgadmin.misc.cloud.starfleet.inventory import is_reachable

        def allow(*cidrs):
            return {'rules': [{'cidr': c} for c in cidrs]}

        self.assertFalse(is_reachable(None, IP))
        self.assertFalse(is_reachable({'rules': []}, IP))
        self.assertTrue(is_reachable(allow('0.0.0.0/0'), IP))
        self.assertTrue(is_reachable(allow('203.0.113.7'), IP))
        self.assertTrue(is_reachable(allow('203.0.113.0/24'), IP))
        self.assertFalse(is_reachable(allow('198.51.100.0/24'), IP))
        self.assertTrue(is_reachable(allow('not-a-cidr', '203.0.113.0/24'),
                                     IP))
        self.assertFalse(is_reachable(allow('not-a-cidr'), IP))
        self.assertFalse(is_reachable(allow('0.0.0.0/0'), '2001:db8::1'))
        self.assertFalse(is_reachable(allow('0.0.0.0/0'), 'garbage'))

    def _test_branches_follow_database(self):
        from pgadmin.misc.cloud.starfleet.inventory import list_inventory
        client = FakeClient([_db(1, 2), _db(2)],
                            {'db-1': [_branch(1), _branch(2)]})
        result = list_inventory(client)
        self.assertEqual(result['client_ip'], IP)
        self.assertEqual([(i['db_id'], i['branch_id'])
                          for i in result['items']],
                         [('db-1', None), ('db-1', 'br-1'),
                          ('db-1', 'br-2'), ('db-2', None)])
        self.assertEqual(result['items'][1]['label'], 'DB 1 › branch-1')
        self.assertEqual(result['items'][1]['host'], 'b1.example.com')
        branch_calls = [p for p, _ in client.gets if 'branches' in p]
        self.assertEqual(branch_calls, ['/managed/v1/databases/db-1/branches'])

    def _test_paging(self):
        from pgadmin.misc.cloud.starfleet import inventory
        old = inventory.PAGE_SIZE
        inventory.PAGE_SIZE = 2
        try:
            client = FakeClient([_db(1), _db(2), _db(3)])
            result = inventory.list_inventory(client)
        finally:
            inventory.PAGE_SIZE = old
        self.assertEqual(len(result['items']), 3)
        pages = [p['offset'] for path, p in client.gets
                 if path == '/managed/v1/databases']
        self.assertEqual(pages, [0, 2])

        class Endless:
            def get(self, path, params=None):
                return [{'id': 'x'}, {'id': 'y'}]

        inventory.PAGE_SIZE, inventory.MAX_PAGES = 2, 3
        try:
            with self.app.test_request_context('/'), \
                    patch.object(self.app.logger, 'warning') as warn:
                rows = list(inventory._pages(Endless(), '/x'))
        finally:
            inventory.PAGE_SIZE, inventory.MAX_PAGES = old, 50
        self.assertEqual(len(rows), 6)
        warn.assert_called_once()

    def _test_branch_unreachable_flag(self):
        from pgadmin.misc.cloud.starfleet.inventory import list_inventory
        closed = {'rules': [{'cidr': '198.51.100.0/24'}]}
        client = FakeClient([_db(1, 1)], {'db-1': [_branch(1, closed)]})
        db, branch = list_inventory(client)['items']
        self.assertTrue(db['reachable'])
        self.assertTrue(db['can_allowlist'])
        self.assertFalse(branch['reachable'])
        self.assertFalse(branch['can_allowlist'])

    def _test_no_secrets(self):
        from pgadmin.misc.cloud.starfleet.inventory import list_inventory
        db = _db(1, 1)
        db['connection'] = {'password': SECRET}
        branch = _branch(1)
        branch['connection'] = {'password': SECRET}
        text = json.dumps(list_inventory(
            FakeClient([db], {'db-1': [branch]})))
        self.assertNotIn('password', text)
        self.assertNotIn(SECRET, text)
