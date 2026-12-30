##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

from pgadmin.utils.route import BaseTestGenerator
from .. import utils


class ParseVariablesFromDbTestCase(BaseTestGenerator):
    """Check that setconfig entries are split into name and value."""

    scenarios = [
        ('Plain value', {
            'rows': [{'setconfig': ['work_mem=64MB']}],
            'expected': [{'name': 'work_mem', 'value': '64MB'}]
        }),
        ('Value containing an equals sign', {
            'rows': [{'setconfig': ['app.jwt_secret=c2VjcmV0LWtleQ==']}],
            'expected': [{'name': 'app.jwt_secret',
                          'value': 'c2VjcmV0LWtleQ=='}]
        }),
        ('Value that is a key=value pair', {
            'rows': [{'setconfig': ['application_name=a=b']}],
            'expected': [{'name': 'application_name', 'value': 'a=b'}]
        }),
        ('Boolean value with role and database', {
            'rows': [{'setconfig': ['enable_seqscan=off'],
                      'user_name': 'role1', 'db_name': 'db1'}],
            'expected': [{'name': 'enable_seqscan', 'value': False,
                          'role': 'role1', 'database': 'db1'}]
        }),
        ('Empty search_path', {
            'rows': [{'setconfig': ['search_path=""']}],
            'expected': [{'name': 'search_path', 'value': "''"}]
        }),
        ('Empty search_path set from the current value', {
            'rows': [{'setconfig': ['search_path=']}],
            'expected': [{'name': 'search_path', 'value': "''"}]
        }),
        ('Blank search_path', {
            'rows': [{'setconfig': ['search_path=   ']}],
            'expected': [{'name': 'search_path', 'value': "''"}]
        }),
        ('search_path with an empty schema name in the list', {
            'rows': [{'setconfig': ['search_path="", pg_temp']}],
            'expected': [{'name': 'search_path', 'value': "'', pg_temp"}]
        }),
        ('search_path with quoted schema names', {
            'rows': [{'setconfig': [
                'search_path="$user", "a""b", """", "x, "", y"']}],
            'expected': [{'name': 'search_path',
                          'value': '"$user", "a""b", """", "x, "", y"'}]
        }),
        ('Empty quotes in another parameter', {
            'rows': [{'setconfig': ['application_name=""']}],
            'expected': [{'name': 'application_name', 'value': '""'}]
        }),
        ('No variables', {
            'rows': [{'setconfig': None}],
            'expected': []
        }),
    ]

    def runTest(self):
        result = utils.parse_variables_from_db(self.rows)
        self.assertEqual(result, {'variables': self.expected})
