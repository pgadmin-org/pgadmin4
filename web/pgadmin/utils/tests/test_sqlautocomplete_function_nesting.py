##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests that autocomplete does not keep descending into nested
CREATE FUNCTION bodies without limit.

_find_function_body() runs in linear time on its own, but each level of
a CREATE FUNCTION nested inside another costs a fresh sqlparse.parse()
of whatever text remains from that point to the end, so unbounded
descent costs time that grows with both the nesting depth and the
remaining text's length -- and deep enough nesting raises a
RecursionError, crashing the request outright rather than merely being
slow. suggest_type() must stop descending past a small depth instead.
"""

from unittest.mock import patch

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils.sqlautocomplete.sqlcompletion import suggest_type, \
    _find_function_body, _MAX_FUNCTION_NESTING

# A fixed expectation, not just a reference to the module constant: if
# _MAX_FUNCTION_NESTING is ever changed to something that no longer
# bounds descent to a small, fixed depth (e.g. raised to 500, which would
# stop re-parsing the whole text on every level just as before the cap
# existed), the tests below must notice and fail, not silently compare
# the new, too-large value against itself.
EXPECTED_MAX_FUNCTION_NESTING = 3


def _nested_functions(levels):
    """CREATE FUNCTION f0() ... AS $t0$ CREATE FUNCTION f1() ... AS $t1$
    ... SELECT 1 ... $t1$ $t0$, properly nested 'levels' deep, with the
    cursor placed right after 'SELECT 1' (inside the innermost body, as
    it would be while a user is typing there)."""
    opens, closes = [], []
    for i in range(levels):
        opens.append('CREATE FUNCTION f%d() RETURNS int AS $t%d$ ' % (i, i))
        closes.append(' $t%d$' % i)
    marker = 'SELECT 1'
    text = ''.join(opens) + marker + ''.join(reversed(closes))
    cursor = len(''.join(opens)) + len(marker)
    return text, text[:cursor]


class FunctionNestingStopsAtCapTestCase(BaseTestGenerator):
    """Pins the fix directly: no matter how many levels a CREATE FUNCTION
    is nested, suggest_type() must stop re-parsing after
    _MAX_FUNCTION_NESTING levels -- not merely happen to run fast."""

    scenarios = [
        ('Far more levels than the depth cap', dict(levels=20)),
    ]

    def runTest(self):
        self.assertEqual(_MAX_FUNCTION_NESTING,
                         EXPECTED_MAX_FUNCTION_NESTING)

        text, before = _nested_functions(self.levels)
        with patch(
            'pgadmin.utils.sqlautocomplete.sqlcompletion._find_function_body',
            wraps=_find_function_body
        ) as mock_find_body:
            suggest_type(text, before)

        # _find_function_body() is called once per nesting level
        # descended into -- the cap must stop that at a small, fixed
        # number of calls, never one per actual level, as it was before
        # the cap existed.
        self.assertLessEqual(mock_find_body.call_count,
                             EXPECTED_MAX_FUNCTION_NESTING)
        self.assertLess(mock_find_body.call_count, self.levels)


class FunctionNestingDoesNotStallTestCase(BaseTestGenerator):
    """Deeply nested CREATE FUNCTION bodies, with the cursor in the
    innermost one, must complete without raising, instead of crashing
    with a RecursionError as reported. 2000 levels is not included here:
    that much nesting trips sqlparse's own 10,000-token hard cap before
    _find_function_body ever descends, so it would pass even without the
    depth cap and would not exercise this fix."""

    scenarios = [
        ('Hundreds of levels, close to the earlier manual report',
         dict(levels=400)),
    ]

    def runTest(self):
        text, before = _nested_functions(self.levels)
        with patch(
            'pgadmin.utils.sqlautocomplete.sqlcompletion._find_function_body',
            wraps=_find_function_body
        ) as mock_find_body:
            suggest_type(text, before)

        self.assertLessEqual(mock_find_body.call_count,
                             EXPECTED_MAX_FUNCTION_NESTING)


class FunctionNestingStillWorksTestCase(BaseTestGenerator):
    """A function genuinely nested inside another (well within the
    depth limit) still gets its own body searched for completions."""

    scenarios = [('Two levels of nesting', dict())]

    def runTest(self):
        text = (
            "CREATE FUNCTION outer_fn() RETURNS void AS $o$ "
            "CREATE FUNCTION inner_fn() RETURNS int AS $i$ "
            "SELECT col FROM t $i$ LANGUAGE sql; "
            "$o$ LANGUAGE plpgsql"
        )
        cursor = text.index('SELECT col') + len('SELECT col FROM t')
        before = text[:cursor]

        # Not asserting the exact suggestion shape (that is covered by the
        # autocomplete suite elsewhere); just that it completes without
        # raising and returns suggestions rather than giving up.
        suggestions = suggest_type(text, before)
        self.assertTrue(suggestions)
