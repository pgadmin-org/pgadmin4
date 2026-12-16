##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""get_server_group() looks a group up by an integer id whatever type the
id arrives as, since a string id is bound as VARCHAR and a PostgreSQL
configuration database has no integer = varchar operator (SQLite converts
it silently, so the endpoint tests cannot show this)."""

from unittest.mock import patch

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils import server_access


class GetServerGroupIdTestCase(BaseTestGenerator):

    scenarios = [
        ('Integer id is looked up as an integer',
         dict(gid=7, expected_lookup=7)),
        ('String id is looked up as an integer',
         dict(gid='7', expected_lookup=7)),
        ('Non-numeric id finds no group',
         dict(gid='not-a-group', expected_lookup=None)),
        ('String id with surrounding spaces finds no group',
         dict(gid=' 7 ', expected_lookup=None)),
        ('Fractional id finds no group rather than a truncated one',
         dict(gid=7.9, expected_lookup=None)),
        ('Fractional string id finds no group',
         dict(gid='7.9', expected_lookup=None)),
        ('Infinite id finds no group',
         dict(gid=float('inf'), expected_lookup=None)),
        ('Non-ASCII digits find no group',
         dict(gid='\u0667', expected_lookup=None)),
        ('Largest integer id is looked up',
         dict(gid=str(2 ** 31 - 1), expected_lookup=2 ** 31 - 1)),
        ('Zero-padded string id is looked up as an integer',
         dict(gid='0' * 5000 + '7', expected_lookup=7)),
        ('String of zeros finds no group',
         dict(gid='000', expected_lookup=None)),
        ('Id beyond the integer range finds no group',
         dict(gid=2 ** 63, expected_lookup=None)),
        ('String id beyond the integer range finds no group',
         dict(gid=str(2 ** 63), expected_lookup=None)),
        ('String id beyond the digit limit of int() finds no group',
         dict(gid='1' * 5000, expected_lookup=None)),
        ('Zero id finds no group',
         dict(gid=0, expected_lookup=None)),
        ('Missing id finds no group',
         dict(gid=None, expected_lookup=None)),
        ('Boolean id finds no group',
         dict(gid=True, expected_lookup=None)),
        ('Non-scalar id finds no group',
         dict(gid=[7], expected_lookup=None)),
    ]

    def runTest(self):
        group = object()
        with patch.object(server_access, 'get_server_groups_for_user',
                          return_value=[group]) as lookup:
            result = server_access.get_server_group(self.gid,
                                                    hide_shared=True)

        if self.expected_lookup is None:
            lookup.assert_not_called()
            self.assertIsNone(result)
            return

        lookup.assert_called_once_with(servergroup_id=self.expected_lookup,
                                       hide_shared=True)
        servergroup_id = lookup.call_args.kwargs['servergroup_id']
        self.assertIs(type(servergroup_id), int)
        self.assertIs(result, group)
