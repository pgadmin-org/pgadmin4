##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The server dialog fills its fields in from a connection string, which is
read by libpq, without saving a server or connecting to it."""

import json

from pgadmin.model import Server
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils

BAD_PORT = 'must have a single port'
NOT_READ = 'could not be read'
NOT_POSTGRES = 'must start with postgresql://'


class ServerParseConnectionStringTestCase(BaseTestGenerator):

    scenarios = [
        ('The URI from the issue', dict(
            string='postgres://scott:tiger@localhost:5432/mydatabase',
            expected=dict(user='scott', password='tiger', host='localhost',
                          port=5432, dbname='mydatabase'))),
        ('A URI with parameters', dict(
            string='postgresql://u@db.example.com/d'
                   '?sslmode=verify-full&connect_timeout=5',
            expected=dict(user='u', host='db.example.com', dbname='d',
                          sslmode='verify-full', connect_timeout='5'))),
        ('Percent-encoded characters in a URI are decoded', dict(
            string='postgresql://u%40corp:p%40ss%2F%3A@h/my%20db',
            expected=dict(user='u@corp', password='p@ss/:', host='h',
                          dbname='my db'))),
        ('An IPv6 address loses its brackets', dict(
            string='postgresql://[::1]:5433/d',
            expected=dict(host='::1', port=5433, dbname='d'))),
        ('Keyword and value pairs', dict(
            string="host=h port=5433 dbname='my db' user=u "
                   "password='it\\'s'",
            expected=dict(host='h', port=5433, dbname='my db', user='u',
                          password="it's"))),
        ('A Unix socket directory', dict(
            string='postgresql:///d?host=/var/run/postgresql',
            expected=dict(host='/var/run/postgresql', dbname='d'))),
        ('Surrounding white space is ignored', dict(
            string='  postgresql://h/d\n',
            expected=dict(host='h', dbname='d'))),
        ('Line breaks in a URI are ignored', dict(
            string='postgresql://u:p@db.example.com:5433/\n  mydatabase'
                   '?sslmode=\r\nrequire',
            expected=dict(user='u', password='p', host='db.example.com',
                          port=5433, dbname='mydatabase',
                          sslmode='require'))),
        ('Keyword and value pairs on several lines', dict(
            string='host=h\nport=5433\nuser=u',
            expected=dict(host='h', port=5433, user='u'))),
        ('Empty values are left out', dict(
            string="host=h user='' port=''",
            expected=dict(host='h'))),
        ('Several hosts on the same port', dict(
            string='postgresql://a:5432,b/d',
            expected=dict(host='a,b', port=5432, dbname='d'))),
        ('Several hosts with numerically equivalent ports', dict(
            string='postgresql://a:05432,b:5432/d',
            expected=dict(host='a,b', port=5432, dbname='d'))),
        ('A port with leading zeros is accepted', dict(
            string='host=a port=00005432',
            expected=dict(host='a', port=5432))),
        ('A zero port is refused', dict(
            string='host=a port=00000', message=BAD_PORT)),
        ('Several hosts on different ports are refused', dict(
            string='postgresql://a:5432,b:5433/d', message=BAD_PORT)),
        ('A port that is not a number is refused', dict(
            string='postgresql://h:abc/d', message=BAD_PORT)),
        ('A port out of range is refused', dict(
            string='postgresql://h:65536/d', message=BAD_PORT)),
        ('An unknown parameter is refused', dict(
            string='postgresql://h/d?nosuch=1', message=NOT_READ,
            not_in='nosuch')),
        ('Invalid URI percent escape does not repeat password', dict(
            string='postgresql://u:p%zz@h/d', message=NOT_READ,
            not_in='p%zz')),
        ('Unquoted space in password does not repeat password', dict(
            string='host=h password=my SECRET', message=NOT_READ,
            not_in='SECRET')),
        ('String with no scheme does not repeat password', dict(
            string='user:SECRET@host/db', message=NOT_READ,
            not_in='SECRET')),
        ('A MySQL URL is refused without repeating its password', dict(
            string='mysql://scott:tiger@h/d', message=NOT_POSTGRES)),
        ('A JDBC URL is refused', dict(
            string='jdbc:postgresql://h/d', message=NOT_POSTGRES)),
        ('A SQLAlchemy URL is refused', dict(
            string='postgresql+psycopg://h/d', message=NOT_POSTGRES)),
        ('A URL in the value of a keyword is accepted', dict(
            string='host=h application_name=https://example.com',
            expected=dict(host='h',
                          application_name='https://example.com'))),
        ('Text that is not a connection string is refused', dict(
            string='localhost', message=NOT_READ)),
        ('Text that cannot be encoded is refused', dict(
            string='host=\udcff', message=NOT_READ)),
        ('A blank string is refused', dict(
            string='  ', message='not specified')),
        ('A missing string is refused', dict(
            string=None, message='not specified')),
    ]

    expected = None
    message = None
    not_in = None

    def _server_count(self):
        with self.app.app_context():
            return Server.query.count()

    def runTest(self):
        before = self._server_count()

        response = self.tester.post(
            '/browser/server/parse_connection_string/{0}/'.format(
                utils.SERVER_GROUP),
            data=json.dumps({'connection_string': self.string}),
            content_type='html/json')
        result = json.loads(response.data)

        if self.expected is not None:
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(result['data'], self.expected)
        else:
            self.assertEqual(response.status_code, 400, response.data)
            self.assertIn(self.message, result['errormsg'])
            self.assertNotIn('tiger', result['errormsg'])
            if self.not_in:
                self.assertNotIn(self.not_in, result['errormsg'])

        self.assertEqual(self._server_count(), before)
