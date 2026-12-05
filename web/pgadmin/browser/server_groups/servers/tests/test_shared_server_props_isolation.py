##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A non-owner of a shared server must not be shown the owner's SSL
key password, OAuth client secret or credential file names, either in
the connection parameters or in the connection string, through the
properties API or the Query Tool's new connection dialog."""

import json

import config
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils
from regression.python_test_utils.test_utils import \
    create_user_wise_test_client
from regression.test_setup import config_data
from . import utils as servers_utils

test_user_details = None
if config.SERVER_MODE:
    test_user_details = config_data['pgAdmin4_test_non_admin_credentials']

# Obviously fake owner-only values that must never reach a non-owner.
OWNER_SECRETS = {
    'sslpassword': 'owner-key-passphrase-example',
    'oauth_client_secret': 'owner-oauth-secret-example',
    'password': 'owner-param-password-example',
    'sslcert': 'owner-example-client.crt',
    'sslkey': 'owner-example-client.key',
    'sslrootcert': 'owner-example-root.crt',
    'passfile': 'owner-example.pgpass',
}


class SharedServerPropertiesIsolationTestCase(BaseTestGenerator):
    """Fetch a shared server's properties as a non-owner."""

    scenarios = [
        ('Non-owner properties hide the owner secrets and paths',
         dict(first=None)),
        # Both of these fetch a connection manager before the non-owner
        # has a SharedServer record, and with the owner's own username
        # shared, that manager is not replaced afterwards.
        ('Non-owner connect status, then properties',
         dict(first='status')),
        ('Non-owner new connection dialog, then properties',
         dict(first='dialog')),
    ]

    def setUp(self):
        servers_utils.restore_server_fixture_on_cleanup(self)
        if config.SERVER_MODE is False:
            self.skipTest(
                "Can not run shared servers test cases in the Desktop mode."
            )
        self.server['shared'] = True
        self.server['shared_username'] = self.server['username']
        self.server['connection_params'] = \
            [{'name': 'sslmode', 'value': 'prefer', 'keyword': 'sslmode'}] + \
            [{'name': k, 'value': v, 'keyword': k}
             for k, v in OWNER_SECRETS.items()]
        url = "/browser/server/obj/{0}/".format(utils.SERVER_GROUP)
        self.server_id = servers_utils.create_server_with_api(self, url)

    def _assert_not_leaked(self, params, conn_str=''):
        leaked = [key for key, value in OWNER_SECRETS.items()
                  if key in params or value in conn_str]
        self.assertEqual(leaked, [], conn_str)
        self.assertEqual(params.get('sslmode'), 'prefer')

    @create_user_wise_test_client(test_user_details)
    def runTest(self):
        if self.first == 'status':
            response = self.tester.get('/browser/server/connect/{0}/{1}'
                                       .format(utils.SERVER_GROUP,
                                               self.server_id))
            self.assertEqual(response.status_code, 200)
        elif self.first == 'dialog':
            response = self.tester.get('/sqleditor/new_connection_dialog')
            self.assertEqual(response.status_code, 200)
            groups = json.loads(response.data.decode('utf-8'))[
                'data']['result']['server_list']
            entries = [s for group in groups.values() for s in group
                       if str(s['value']) == str(self.server_id)]
            self.assertEqual(len(entries), 1)
            self._assert_not_leaked(
                {p['name']: p['value']
                 for p in entries[0]['connection_params'] or []})

        url = '/browser/server/obj/{0}/{1}'.format(
            utils.SERVER_GROUP, self.server_id)
        # Twice: the first request is the one that creates the
        # non-owner's own SharedServer record.
        for _ in range(2):
            response = self.tester.get(url, follow_redirects=True)
            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data.decode('utf-8'))
            self._assert_not_leaked(
                {p['name']: p['value']
                 for p in data.get('connection_params') or []},
                data.get('connection_string') or '')

    def tearDown(self):
        utils.delete_server_with_api(self.tester, self.server_id)
