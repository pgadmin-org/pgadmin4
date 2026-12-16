##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A server can only be added to, or moved to, a server group that the
current user owns. This holds for every endpoint that takes a group from
the request: creating or updating a server, testing a connection, an ad hoc
workspace connection and a cloud deployment."""

import json
import uuid

from pgadmin.model import db, Server, ServerGroup, User
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils
from .utils import restore_server_fixture_on_cleanup

NOT_FOUND = 'Server group not found.'


class ServerGroupOwnershipTestCase(BaseTestGenerator):

    scenarios = [
        ("Create a server in another user's group is refused",
         dict(action='create', group='other', expected=400)),
        ("Create a server without a group is refused",
         dict(action='create', group=None, expected=400)),
        # The dialog sends the group id as a string, which a PostgreSQL
        # configuration database will not compare with an integer column.
        ("Create a server in the user's own group given as a string is "
         "accepted",
         dict(action='create', group='own', as_str=True, expected=200)),
        ("Create a server in a non-numeric group is refused",
         dict(action='create', group='bogus', expected=400)),
        ("Move a server to another user's group is refused",
         dict(action='update', group='other', expected=400)),
        ("Move a server to another of the user's own groups is accepted",
         dict(action='update', group='own', expected=200)),
        ("Move a server to the user's own group given as a string is "
         "accepted",
         dict(action='update', group='own', as_str=True, expected=200)),
        ("Move a server to a non-numeric group is refused",
         dict(action='update', group='bogus', expected=400)),
        ("Test connection in another user's group is refused",
         dict(action='test_connection', group='other', expected=400)),
        ("Ad hoc connection in another user's group is refused",
         dict(action='adhoc', group='other', expected=400)),
        ("Ad hoc connection without a group uses the user's own group",
         dict(action='adhoc', group=None, expected=None)),
        ("Cloud deployment in another user's group is refused",
         dict(action='cloud', group='other', expected=400)),
        ("Cloud deployment without a group is refused",
         dict(action='cloud', group=None, expected=400)),
    ]

    def setUp(self):
        restore_server_fixture_on_cleanup(self)
        self.server_id = None
        suffix = uuid.uuid4().hex[:12]
        self.name = 'pga_sg_owner_{0}'.format(suffix)

        with self.app.app_context():
            # Another user, owning a group of its own, and a second group
            # owned by the user running the tests.
            owner = User(username=self.name,
                         email='{0}@example.com'.format(self.name),
                         active=True, auth_source='internal')
            db.session.add(owner)
            db.session.flush()
            current_owner = ServerGroup.query.filter_by(
                id=utils.SERVER_GROUP).first().user_id
            other = ServerGroup(user_id=owner.id, name=self.name)
            own = ServerGroup(user_id=current_owner, name=self.name)
            db.session.add_all([other, own])
            db.session.commit()
            self.owner_id = owner.id
            self.gids = {'other': other.id, 'own': own.id}
        self.group_ids = dict(self.gids, bogus='not-a-group')

    def _post(self, url, data):
        return self.tester.post(url, data=json.dumps(data),
                                content_type='html/json')

    def _servers_named(self):
        with self.app.app_context():
            return Server.query.filter_by(name=self.name).count()

    def _group_of(self, sid):
        with self.app.app_context():
            return Server.query.filter_by(id=sid).first().servergroup_id

    def runTest(self):
        gid = self.group_ids.get(self.group)
        if getattr(self, 'as_str', False):
            gid = str(gid)
        server = dict(self.server, name=self.name)

        if self.action == 'create':
            response = self._post(
                '/browser/server/obj/{0}/'.format(utils.SERVER_GROUP),
                dict(server, gid=gid))
            if response.status_code == 200:
                self.server_id = json.loads(response.data)['node']['_id']
        elif self.action == 'update':
            response = self._post(
                '/browser/server/obj/{0}/'.format(utils.SERVER_GROUP),
                server)
            self.assertEqual(response.status_code, 200, response.data)
            self.server_id = json.loads(response.data)['node']['_id']
            response = self.tester.put(
                '/browser/server/obj/{0}/{1}'.format(
                    utils.SERVER_GROUP, self.server_id),
                data=json.dumps({'id': self.server_id, 'gid': gid}),
                content_type='html/json')
        elif self.action == 'test_connection':
            response = self._post(
                '/browser/server/test_connection/{0}/'.format(
                    utils.SERVER_GROUP),
                dict(server, gid=gid, password=server['db_password']))
        elif self.action == 'adhoc':
            data = dict(server_name=self.name, did=server['db'],
                        host=server['host'], port=server['port'],
                        user=server['username'])
            if gid is not None:
                data['gid'] = gid
            response = self.tester.post(
                '/misc/workspace/adhoc_connect_server',
                data=json.dumps(data), content_type='application/json')
        else:
            response = self._post('/cloud/deploy', dict(
                cloud='aws', db_details={'gid': gid}))

        if self.expected is None:
            # Whether the connection succeeds does not matter here, only
            # the group the new server was filed under.
            with self.app.app_context():
                row = Server.query.filter_by(name=self.name).first()
                self.assertIsNotNone(row, response.data)
                self.assertEqual(row.servergroup_id, utils.SERVER_GROUP)
            return

        self.assertEqual(response.status_code, self.expected, response.data)

        if self.expected == 200:
            self.assertEqual(self._group_of(self.server_id),
                             self.gids[self.group])
            return

        self.assertEqual(json.loads(response.data)['errormsg'], NOT_FOUND)
        if self.server_id is not None:
            # The server stays in the group it was created in.
            self.assertEqual(self._group_of(self.server_id),
                             utils.SERVER_GROUP)
        else:
            self.assertEqual(self._servers_named(), 0)

    def tearDown(self):
        if self.server_id is not None:
            utils.delete_server_with_api(self.tester, self.server_id)
        with self.app.app_context():
            Server.query.filter_by(name=self.name).delete()
            ServerGroup.query.filter(
                ServerGroup.id.in_(self.gids.values())).delete()
            User.query.filter_by(id=self.owner_id).delete()
            db.session.commit()
