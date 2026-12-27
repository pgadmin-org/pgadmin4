##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Helpers for working with the text of SQL queries"""

import re

# A "$" within an identifier, e.g. a$b$, doesn't start a dollar quote
_DOLLAR_TAG_RE = re.compile(r'(?<![\w$])\$(?:[^\W\d]\w*)?\$')
_ESCAPE_STRING_PREFIX_RE = re.compile(r'[^\w$]?[eE]')


def strip_trailing_semicolons(query):
    """Strip trailing SQL statement semicolons and what follows them.

    pgAdmin wraps some queries in parentheses, e.g. COPY (...) TO STDOUT
    or SELECT * FROM (...), where PostgreSQL rejects a trailing semicolon.
    Scan forward past quoted literals/identifiers and SQL comments so
    semicolons inside comments (e.g. ``-- c;\\n``) or strings are not
    mistaken for statement terminators, and trailing newlines terminating
    ``--`` comments are preserved. Only whitespace and comments can follow
    the semicolons, and they are removed too.
    """
    n = len(query)
    i = 0
    trailing_semi_start = None

    while i < n:
        ch = query[i]

        # Single-quoted string literal ('...' with '' escaping, and
        # backslash escapes in E'...')
        if ch == "'":
            trailing_semi_start = None
            is_escape_string = _ESCAPE_STRING_PREFIX_RE.fullmatch(
                query[max(i - 2, 0):i])
            i += 1
            while i < n:
                if is_escape_string and query[i] == '\\':
                    i += 2
                elif query[i] == "'":
                    if i + 1 < n and query[i + 1] == "'":
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    i += 1
            continue

        # Double-quoted identifier ("..." with "" escaping)
        if ch == '"':
            trailing_semi_start = None
            i += 1
            while i < n:
                if query[i] == '"':
                    if i + 1 < n and query[i + 1] == '"':
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    i += 1
            continue

        # Dollar-quoted string ($tag$...$tag$)
        if ch == '$':
            m = _DOLLAR_TAG_RE.match(query, i)
            if m:
                trailing_semi_start = None
                tag = m.group(0)
                close_pos = query.find(tag, m.end())
                if close_pos == -1:
                    i = n
                else:
                    i = close_pos + len(tag)
                continue

        # Line comment (-- ... up to newline; leave newline intact)
        if ch == '-' and i + 1 < n and query[i + 1] == '-':
            i += 2
            while i < n and query[i] not in ('\n', '\r'):
                i += 1
            continue

        # Nested block comment (/* ... */)
        if ch == '/' and i + 1 < n and query[i + 1] == '*':
            depth = 1
            i += 2
            while i < n and depth > 0:
                if query[i:i + 2] == '/*':
                    depth += 1
                    i += 2
                elif query[i:i + 2] == '*/':
                    depth -= 1
                    i += 2
                else:
                    i += 1
            continue

        if ch == ';':
            if trailing_semi_start is None:
                trailing_semi_start = i
        elif not ch.isspace():
            trailing_semi_start = None

        i += 1

    if trailing_semi_start is not None:
        return query[:trailing_semi_start]
    return query
