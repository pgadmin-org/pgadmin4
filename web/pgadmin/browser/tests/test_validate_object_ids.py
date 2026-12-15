##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""PGChildNodeView.validate_object_ids() must accept only the object ids of
a multi-delete request that are plain non-negative integers, and reject
anything else.

The multi-delete routes of several node types read ids from the request
body and interpolate them into SQL (WHERE oid = {{ id }}::oid), so a
non-integer id would be an injection vector (CWE-89). The single-object
routes are already safe, as their id comes from an <int:...> URL rule.

The check only validates. Many routes use the raw value from the request
body rather than the integers it returns, which is safe only because a
value that passes is a number or a string of bare ASCII digits. The
scenarios below, for padding, signs and other digit characters, pin that
down: they must stay rejected.
"""

from pgadmin.browser.utils import PGChildNodeView
from pgadmin.utils.route import BaseTestGenerator


class ValidateObjectIdsTestCase(BaseTestGenerator):
    """Good id lists come back as ints; anything non-integer raises."""

    scenarios = [
        ('Integers pass through', dict(
            ids=[1, 2, 3], expected=[1, 2, 3])),
        ('Numeric strings are accepted as integers', dict(
            ids=['10', '20'], expected=[10, 20])),
        ('Empty list is allowed', dict(ids=[], expected=[])),
        ('Stacked-statement payload is rejected', dict(
            ids=['0 OR 1=1; DROP TABLE x; --'], expected=ValueError)),
        ('Trailing injection is rejected', dict(
            ids=['1; SELECT pg_sleep(5)'], expected=ValueError)),
        ('A non-numeric string is rejected', dict(
            ids=['abc'], expected=ValueError)),
        ('None in the list is rejected', dict(
            ids=[1, None], expected=ValueError)),
        ('One bad id rejects the whole list', dict(
            ids=[1, '2); DROP', 3], expected=ValueError)),
        # Stricter-than-int() cases: int() would quietly accept these and
        # hide a bad request, or raise an uncaught error.
        ('A float id is rejected, not truncated to int', dict(
            ids=[1.9], expected=ValueError)),
        ('Infinity is rejected, not an uncaught 500', dict(
            ids=[float('inf')], expected=ValueError)),
        ('A boolean is rejected', dict(
            ids=[True], expected=ValueError)),
        ('A bare string is rejected, not split into digits', dict(
            ids='123', expected=ValueError)),
        ('A nested list is rejected', dict(
            ids=[[1, 2]], expected=ValueError)),
        ('A negative-looking string is rejected', dict(
            ids=['-1'], expected=ValueError)),
        ('A negative integer is rejected', dict(
            ids=[-5], expected=ValueError)),
        ('Zero is accepted', dict(ids=[0, '0'], expected=[0, 0])),
        # The routes may use the raw string, so nothing may surround the
        # digits: accepting ' 12 ' would pass a value other than the one
        # that was checked.
        ('A string padded with spaces is rejected', dict(
            ids=[' 12 '], expected=ValueError)),
        ('A string with trailing space is rejected', dict(
            ids=['12 '], expected=ValueError)),
        ('A string with leading space is rejected', dict(
            ids=[' 12'], expected=ValueError)),
        ('A string with a trailing newline is rejected', dict(
            ids=['12\n'], expected=ValueError)),
        ('A string with a leading tab is rejected', dict(
            ids=['\t12'], expected=ValueError)),
        ('A string with a plus sign is rejected', dict(
            ids=['+12'], expected=ValueError)),
        ('An empty string is rejected', dict(
            ids=[''], expected=ValueError)),
        ('A string of only spaces is rejected', dict(
            ids=['   '], expected=ValueError)),
        ('Non-ASCII digits are rejected', dict(
            ids=['\u0661\u0662'], expected=ValueError)),
        ('A superscript digit is rejected', dict(
            ids=['\u00b2'], expected=ValueError)),
        # Deliberately no upper limit (see coerce_object_ids): a very
        # large number is only digits and cannot carry SQL.
        ('A very large integer is accepted', dict(
            ids=[10 ** 20], expected=[10 ** 20])),
        ('A very large digit string is accepted', dict(
            ids=['99999999999999999999'], expected=[10 ** 20 - 1])),
    ]

    def setUp(self):
        pass

    def runTest(self):
        # The error message is built with gettext, which needs a request
        # context; the delete routes always have one.
        with self.app.test_request_context('/'):
            if self.expected is ValueError:
                self.assertRaises(
                    ValueError, PGChildNodeView.validate_object_ids,
                    self.ids)
            else:
                self.assertEqual(
                    PGChildNodeView.validate_object_ids(self.ids),
                    self.expected)

    def tearDown(self):
        pass
