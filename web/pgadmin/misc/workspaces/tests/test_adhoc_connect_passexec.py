##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""An adhoc connect clones the server it is given. The clone of an owner's
own server keeps the owner's password exec command, but the clone a user
makes of someone else's shared server must not carry the owner's command:
the user would run it, or see it, as their own.

What the non-owner keeps is the command they chose themselves on their own
SharedServer record. The owner's command is never kept, and neither is a
choice to inherit it, as the clone has no owner to inherit from.

The owner's clone is checked in desktop mode too, where it must keep the
command as well. The non-owner tests are skipped there (single user, no
shared servers).
"""

import json

import config

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.browser.server_groups.servers.tests.utils import \
    restore_server_fixture_on_cleanup, own_server_group
from regression.python_test_utils import test_utils as utils
from regression.test_setup import config_data
from regression.python_test_utils.test_utils import \
    create_user_wise_test_client

test_user_details = None
if config.SERVER_MODE:
    test_user_details = config_data['pgAdmin4_test_non_admin_credentials']

# Obviously fake values that belong to the owner of the shared server.
OWNER_PASSEXEC = dict(
    passexec_cmd='echo owner-cmd-example',
    passexec_name='owner-named-example',
    passexec_expiration=77,
)

# What the clone has when it carries no password exec command.
NO_PASSEXEC = dict(passexec_cmd=None, passexec_name=None,
                   passexec_expiration=None)


def _create_shared_server(test):
    """As the admin, create a shared server that has a password exec
    command, and remember its id."""
    restore_server_fixture_on_cleanup(test)
    test.server['shared'] = True
    response = test.tester.post(
        '/browser/server/obj/{0}/'.format(utils.SERVER_GROUP),
        data=json.dumps(test.server), content_type='html/json')
    test.assertEqual(response.status_code, 200)
    test.shared_sid = json.loads(
        response.data.decode('utf-8'))['node']['_id']

    # Set the command directly: server mode refuses a free-text command
    # through the API, and the clone must still not carry one that is
    # already stored.
    from pgadmin.model import db, Server
    with test.app.app_context():
        Server.query.filter_by(id=test.shared_sid).update(OWNER_PASSEXEC)
        db.session.commit()


def _add_own_choice(test, email, name, expiration):
    """Give the non-admin user their own SharedServer record for the shared
    server, with the password exec choice they made on it."""
    from pgadmin.model import db, Server, SharedServer, User
    with test.app.app_context():
        owner = Server.query.filter_by(id=test.shared_sid).first()
        user = User.query.filter_by(username=email).first()
        # Deleting a shared server does not delete its SharedServer rows,
        # and SQLite reuses the Server id, so an earlier test can leave a
        # row for this (osid, user_id). Clear it to be order-independent.
        SharedServer.query.filter_by(
            osid=owner.id, user_id=user.id).delete()
        db.session.add(SharedServer(
            osid=owner.id, user_id=user.id, server_owner='owner',
            servergroup_id=owner.servergroup_id, name=owner.name,
            host=owner.host, port=owner.port,
            maintenance_db=owner.maintenance_db, username=owner.username,
            save_password=0, shared=True, tunnel_port=22,
            passexec_name=name, passexec_expiration=expiration))
        db.session.commit()


def _adhoc_rows(test, email):
    from pgadmin.model import Server, User
    with test.app.app_context():
        user = User.query.filter_by(username=email).first()
        return [dict(passexec_cmd=s.passexec_cmd,
                     passexec_name=s.passexec_name,
                     passexec_expiration=s.passexec_expiration)
                for s in Server.query.filter_by(
                    is_adhoc=1, user_id=user.id).all()]


def _adhoc_connect(test, gid):
    data = dict(
        server_name='adhoc_passexec_probe',
        did=test.server.get('did', 1),
        sid=test.shared_sid,
        host=test.server['host'],
        port=test.server['port'],
        user=test.server['username'],
    )
    # The connection attempt itself may fail; what matters is the row.
    test.tester.post('/misc/workspace/adhoc_connect_server',
                     data=json.dumps(data), content_type='application/json')


def _cleanup(test):
    from pgadmin.model import db, Server, SharedServer
    with test.app.app_context():
        for s in Server.query.filter_by(is_adhoc=1).all():
            db.session.delete(s)
        SharedServer.query.filter_by(osid=test.shared_sid).delete()
        db.session.commit()
    if test.shared_sid:
        utils.delete_server_with_api(test.__class__.tester, test.shared_sid)


class AdhocCloneOwnerPassexecTestCase(BaseTestGenerator):
    """The owner cloning their own server keeps their own command."""

    scenarios = [
        ('owner clone keeps the owner\'s password exec command', dict()),
    ]

    def setUp(self):
        self.shared_sid = None
        _create_shared_server(self)

    def runTest(self):
        # The owner is the logged-in admin in server mode, and the desktop
        # user in desktop mode.
        owner_name = \
            config_data['pgAdmin4_login_credentials']['login_username'] \
            if config.SERVER_MODE else config.DESKTOP_USER
        _adhoc_connect(self, utils.SERVER_GROUP)

        rows = _adhoc_rows(self, owner_name)
        self.assertEqual(len(rows), 1, 'Expected one adhoc row.')
        self.assertEqual(rows[0], OWNER_PASSEXEC)

    def tearDown(self):
        _cleanup(self)


class AdhocCloneNonOwnerPassexecTestCase(BaseTestGenerator):
    """A non-owner's clone never carries the owner's command, and keeps
    only the command the non-owner chose."""

    scenarios = [
        ('no record of their own: no command',
         dict(own=None, expected=NO_PASSEXEC)),
        ('chose to inherit the owner\'s command: no command',
         dict(own=(None, 5), expected=NO_PASSEXEC)),
        ('chose no command: no command',
         dict(own=('', 5), expected=NO_PASSEXEC)),
        ('chose a command of their own: keeps it, and its expiration',
         dict(own=('own-named-example', 5),
              expected=dict(passexec_cmd=None,
                            passexec_name='own-named-example',
                            passexec_expiration=5))),
    ]

    def setUp(self):
        self.shared_sid = None
        if not config.SERVER_MODE:
            self.skipTest('Shared servers only exist in server mode.')
        _create_shared_server(self)
        if self.own is not None:
            _add_own_choice(self, test_user_details['login_username'],
                            *self.own)

    @create_user_wise_test_client(test_user_details)
    def runTest(self):
        email = test_user_details['login_username']
        gid = own_server_group(self, email)
        _adhoc_connect(self, gid)

        rows = _adhoc_rows(self, email)
        self.assertEqual(len(rows), 1, 'Expected one adhoc row.')
        self.assertEqual(rows[0], self.expected)
        self.assertNotIn(
            'owner', json.dumps(rows[0]),
            'The owner\'s command reached the clone.')

    def tearDown(self):
        _cleanup(self)
