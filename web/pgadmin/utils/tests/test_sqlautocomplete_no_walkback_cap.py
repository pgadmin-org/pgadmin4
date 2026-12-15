##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Ordinary statements with a long run of bare values, CASE branches or
WHERE conditions before the cursor must still get real completions, not
just avoid crashing.

An earlier version of this fix added an artificial step counter in
SqlStatement.reduce_to_prev_keyword() that stopped completion outright
past a small, fixed number of keyword walk-backs. That broke ordinary
statements that walk back more than that many steps -- a CASE with a
handful of branches, a run of DEFAULT NULL arguments, or a WHERE with
several IS NOT NULL conditions all cross it easily. Reverted; this pins
the regression down so it doesn't come back.

Genuinely pathological input (hundreds of WHEN/THEN pairs, or hundreds
of bare values) is a separate, pre-existing performance issue, not
introduced or fixed by this PR, and is tracked separately rather than
covered by a test here: every keyword walk-back re-parses via
find_prev_keyword(), and input deep enough eventually hits sqlparse's
own internal recursion limit (sqlparse/engine/filter_stack.py), which it
re-raises as its own SQLParseError -- already caught by suggest_type()'s
existing try/except -- rather than letting a bare RecursionError escape,
but only after a cost of several seconds per request, which is exactly
the pre-existing stall this fix does not touch.
"""

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils.sqlautocomplete.sqlcompletion import Column, Function, \
    Keyword, suggest_type


class OrdinaryLongStatementsStillCompleteTestCase(BaseTestGenerator):
    """Statements ordinary enough to appear in real SQL, but long enough
    to have walked back more steps than an arbitrary small cap would
    allow, must still return real completions."""

    scenarios = [
        ('An INSERT with far more bare values than an arbitrary small '
         'cap would allow', dict(
             full_text=lambda: 'INSERT INTO t VALUES (' +
             ', '.join(['NULL'] * 30),
             cut_before='NULL',
         )),
        ('A WHERE with several IS NOT NULL conditions', dict(
            full_text=lambda: 'SELECT * FROM t WHERE ' + ' AND '.join(
                'col%d IS NOT NULL' % i for i in range(10)) + ' AND ',
            cut_before=None,
        )),
    ]

    def runTest(self):
        full_text = self.full_text()
        if self.cut_before:
            before = full_text[:full_text.rfind(self.cut_before)]
        else:
            before = full_text
        suggestions = suggest_type(full_text, before)
        self.assertTrue(suggestions)
        kinds = {type(s) for s in suggestions}
        self.assertTrue(kinds & {Column, Function, Keyword})
