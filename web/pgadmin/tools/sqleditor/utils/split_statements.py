##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Split a script into its statements, by the rules PostgreSQL has for them.

sqlparse is not used for this. It joins or breaks statements that are common
in PostgreSQL, such as those with the string 'C:\\' or the operator #>.
"""

import re

# Only these are spaces. Any character that is not ASCII, even a no-break space
# or a combining accent, can be part of a name or of the tag of a dollar quote.
_SPACES = ' \t\n\r\f\v'
_NAME_START = r'A-Za-z_\x80-\U0010ffff'
_NAME = _NAME_START + '0-9'
# What a script consists of, as far as finding the end of a statement goes.
_TOKENS = rf"""
    (?P<space>[ \t\n\r\f\v]+)
  | (?P<comment>--[^\r\n]*|/\*)
  | (?P<dollar>\$(?:[{_NAME_START}][{_NAME}]*)?\$)
  | (?P<word>[{_NAME_START}][{_NAME}$]*)
  | (?P<other>"(?:[^"]|"")*(?:"|\Z)|[$]?[0-9][{_NAME}$]*|.)
"""
_ESCAPED_STRING = r"'(?:[^'\\]|\\.|'')*(?:'|\Z)"
_STRING = r"'(?:[^']|'')*(?:'|\Z)"
# A string goes on in the next quotes if there is a new line before them, with
# nothing else but spaces and comments. It has the E only at the start.
_CONTINUED = (r'[ \t\f\v]*(?:--[^\r\n]*)?[\r\n]'
              r'(?:[ \t\n\r\f\v]|--[^\r\n]*[\r\n])*')

_FLAGS = re.VERBOSE | re.DOTALL
_STANDARD = re.compile(
    '(?P<string>[eE]' + _ESCAPED_STRING + '(?:' + _CONTINUED +
    _ESCAPED_STRING + ')*|' + _STRING + ')|' + _TOKENS, _FLAGS)
_NOT_STANDARD = re.compile(
    '(?P<string>[eE]?' + _ESCAPED_STRING + ')|' + _TOKENS, _FLAGS)
_COMMENT_EDGE = re.compile(r'/\*|\*/')

_EXPLAINABLE = {'SELECT', 'INSERT', 'UPDATE', 'DELETE', 'MERGE', 'VALUES',
                'TABLE', 'WITH', 'EXECUTE', 'DECLARE'}
# The start of the CREATE commands that can have a query, as words. TABLE can
# also come later in others, as in CREATE FUNCTION f() RETURNS TABLE.
_CREATE_FROM_QUERY = re.compile(
    r'CREATE (?:(?:(?:GLOBAL |LOCAL )?TEMP(?:ORARY)? |UNLOGGED )?TABLE|'
    r'MATERIALIZED VIEW) ')


def split_statements(sql, standard_strings=True):
    """
    Split a script into its statements.

    Args:
        sql: the script
        standard_strings: False if the server's standard_conforming_strings
        setting is off, so that a backslash escapes in any string.

    Returns:
        A list with a dict for each statement, leaving out empty ones:
        * sql - its text, without the semicolon.
        * start - the position of the text in the script, from 0.
        * start_line - the line that is on, from 1.
        * start_col - the position in that line, from 0.
        * words - its keywords and names in upper case, except for those that
          are quoted, or that are in parentheses after the first one.
    """
    pattern = _STANDARD if standard_strings else _NOT_STANDARD
    statements = []
    start = pos = depth = blocks = body_depth = 0
    # Where the words start of the statement in the body of a function.
    inner = 0
    has_tokens = False
    words = []
    # The last tokens, to tell keywords from names such as begin.atomic.
    last = ()

    def add(end):
        text = sql[start:end]
        if has_tokens:
            begin = start + len(text) - len(text.lstrip(_SPACES))
            statements.append({
                'sql': text.strip(_SPACES),
                'start': begin,
                'start_line': sql.count('\n', 0, begin) + 1,
                'start_col': begin - sql.rfind('\n', 0, begin) - 1,
                'words': words
            })

    while pos < len(sql):
        match = pattern.match(sql, pos)
        kind, token = match.lastgroup, match.group()
        end = match.end()
        if kind == 'comment':
            pos = _end_of_comment(sql, pos) if token == '/*' else end
            continue
        if kind == 'space':
            pos = end
            continue

        if token == ';' and depth == 0 and blocks == 0:
            add(pos)
            start = end
            has_tokens = False
            words = []
        else:
            has_tokens = True
        if token == ';' and depth == 0:
            inner = len(words)
            body_depth = blocks
        last = (*last[-2:], token.upper())

        if kind == 'dollar':
            closing = sql.find(token, end)
            end = closing + len(token) if closing >= 0 else len(sql)
        elif kind == 'word' and (depth == 0 or not words):
            # The first one counts in (SELECT 1) UNION SELECT 2 too.
            words.append(token.upper())
            outer = blocks
            blocks = _count_blocks(words[inner:inner + 4], last, blocks,
                                   body_depth)
            if blocks > outer and token.upper() == 'ATOMIC':
                inner = len(words)
                body_depth = blocks
        elif token == '(':
            depth += 1
        elif token == ')':
            depth = max(depth - 1, 0)
        pos = end

    add(len(sql))
    return statements


def _end_of_comment(sql, pos):
    """Return the end of the comment at pos. They can be nested."""
    depth = 0
    for match in _COMMENT_EDGE.finditer(sql, pos):
        depth += 1 if match.group() == '/*' else -1
        if depth == 0:
            return match.end()
    return len(sql)


def _count_blocks(words, last, blocks, body_depth):
    """
    Return the number of blocks that are open after the last word. The body
    of a function or procedure can be written as BEGIN ATOMIC ... END, with
    semicolons in it.

    Args:
        words: the first four of the statement, see split_statements(), or
        of the one in the body that the last word is in
        last: the last three tokens, including punctuation, in upper case
        blocks: the number of blocks that were open before the last word
        body_depth: blocks open at the start of this inner statement
    """
    # The body comes after the arguments, and a name has a dot before it.
    if last[1:] == ('BEGIN', 'ATOMIC') and last[0] != '.' and \
            words[0] == 'CREATE' and {'FUNCTION', 'PROCEDURE'} & set(words):
        return blocks + 1
    # After t.as, CASE and END can be bare aliases. Only an open CASE
    # needs its END here, as in CASE WHEN true THEN t.as END.
    if blocks == 0 or last[-2] == '.':
        return blocks
    if last[-2] == 'AS' and not (
            last[0] == '.' and last[-1] == 'END' and blocks > body_depth):
        return blocks
    return blocks + {'CASE': 1, 'END': -1}.get(last[-1], 0)


def is_explainable(words):
    """
    Return whether EXPLAIN gives the plan of a statement.

    REFRESH MATERIALIZED VIEW is not among them. EXPLAIN accepts it, but
    returns no plan, and doesn't refresh the view even with ANALYZE.

    Args:
        words: from split_statements()
    """
    if not words:
        return False
    if words[0] == 'CREATE':
        return 'AS' in words and \
            _CREATE_FROM_QUERY.match(' '.join(words)) is not None
    return words[0] in _EXPLAINABLE
