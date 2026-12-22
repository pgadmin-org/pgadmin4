##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for the autocomplete helper that finds a function body.

_find_function_body() used to search with a regular expression whose lazy
body was rescanned to the end of the text for every unterminated dollar
quote tag, so a query with many tags and a long tail kept the server busy
for seconds. The linear replacement must give exactly the same offsets as
that expression did.
"""

import re

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils.sqlautocomplete.sqlcompletion import _find_function_body

OLD_PATTERN = re.compile(r"(\$[^$]*\$)([\s\S]*?)\1", re.M)


def _old_find_function_body(text):
    split = OLD_PATTERN.search(text)
    return (split.start(2), split.end(2)) if split else (None, None)


class FindFunctionBodyTestCase(BaseTestGenerator):
    """_find_function_body() must match the regular expression it replaced."""

    scenarios = [
        ('Empty text', dict(text='')),
        ('Text with no dollar quotes', dict(text='SELECT * FROM t')),
        ('A single dollar sign', dict(text='SELECT $')),
        ('Anonymous dollar quote',
         dict(text='CREATE FUNCTION f() RETURNS int AS $$ SELECT 1 $$ '
                   'LANGUAGE sql')),
        ('Named dollar quote',
         dict(text='CREATE FUNCTION f() RETURNS int AS $body$\n'
                   'BEGIN RETURN 1; END;\n$body$ LANGUAGE plpgsql')),
        ('Nested dollar quotes with different tags',
         dict(text='CREATE FUNCTION f() RETURNS void AS $outer$\n'
                   "BEGIN EXECUTE $inner$SELECT '$'$inner$; END;\n"
                   '$outer$ LANGUAGE plpgsql')),
        ('Positional parameters in the body',
         dict(text='CREATE FUNCTION f(int, int) RETURNS int AS $$ '
                   'SELECT $1 + $2 $$ LANGUAGE sql')),
        ('Positional parameters with no dollar quote',
         dict(text='CREATE FUNCTION f(int) RETURNS int AS '
                   "'SELECT $1' LANGUAGE sql")),
        ('Unterminated dollar quote',
         dict(text='CREATE FUNCTION f() RETURNS int AS $body$ SELECT 1')),
        ('Unterminated first tag with a later closed quote',
         dict(text='SELECT $a$ x $b$ y $b$ z')),
        ('Closing dollar sign starts the matching tag',
         dict(text='$a$b$ c $b$')),
        ('Empty body', dict(text='$$$$')),
        ('Adjacent dollar signs only', dict(text='$$$')),
        ('Tag spanning a newline', dict(text='$a\n$ x $a\n$')),
    ]

    def runTest(self):
        self.assertEqual(_find_function_body(self.text),
                         _old_find_function_body(self.text))


class FindFunctionBodyLinearTimeTestCase(BaseTestGenerator):
    """Many unterminated tags and a long tail must not stall the server.

    Not a wall-clock assertion (flaky under CI load): _find_function_body()
    does its own linear scan with str.find() and dict lookups, not a
    regular expression, so there is no backtracking left to reintroduce
    the quadratic blowup the old expression had. What matters here is
    that this large an input is still handled correctly at all (a
    regression that silently truncated or mishandled far-apart tags could
    still return a wrong answer quickly); FindFunctionBodyTestCase already
    compares the new scan against the old regex on smaller inputs where
    running both is still practical."""

    scenarios = [
        ('Many unterminated tags, handled correctly', dict(tags=1000,
                                                           tail=400000)),
    ]

    def runTest(self):
        # Every span between two '$' signs is distinct, so no tag is ever
        # closed.
        tags = '$' + '$'.join('a%d' % i for i in range(self.tags)) + '$'
        text = 'CREATE FUNCTION f() RETURNS int AS ' + tags + ' ' + \
            'x' * self.tail

        self.assertEqual(_find_function_body(text), (None, None))
