##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

from pgadmin.tools.sqleditor.utils.split_statements import \
    is_explainable, split_statements
from pgadmin.utils.route import BaseTestGenerator


class SplitStatementsTest(BaseTestGenerator):
    """Check that a script is split as PostgreSQL would."""

    scenarios = [
        ('Statements', dict(
            sql='SELECT 1; UPDATE t SET a = 1;SELECT 2',
            expected=['SELECT 1', 'UPDATE t SET a = 1', 'SELECT 2'])),
        ('Empty statements and comments are left out', dict(
            sql=' ;; SELECT 1; -- done;\n /* ; */ ;', expected=['SELECT 1'])),
        ('No statement', dict(sql=' \n-- nothing', expected=[])),
        ('Comments are kept in a statement', dict(
            sql='/*+ SeqScan(t) */ SELECT 1; SELECT 2 -- two; 2\n;',
            expected=['/*+ SeqScan(t) */ SELECT 1',
                      'SELECT 2 -- two; 2'])),
        ('Nested comment', dict(
            sql='SELECT 1 /* a /* ; */ ; */; SELECT 2',
            expected=['SELECT 1 /* a /* ; */ ; */', 'SELECT 2'])),
        ('String', dict(
            sql="SELECT 'a;''b;'; SELECT 2",
            expected=["SELECT 'a;''b;'", 'SELECT 2'])),
        ('A backslash is not special in a string', dict(
            sql=r"SELECT 'C:\'; DELETE FROM t; SELECT 'x'",
            expected=[r"SELECT 'C:\'", 'DELETE FROM t', "SELECT 'x'"])),
        ('A backslash is special without standard_conforming_strings', dict(
            sql=r"SELECT 'a\'; b'; SELECT 2", standard_strings=False,
            expected=[r"SELECT 'a\'; b'", 'SELECT 2'])),
        ('Escape string', dict(
            sql=r"SELECT E'a\'; b', e'\\'; SELECT 2",
            expected=[r"SELECT E'a\'; b', e'\\'", 'SELECT 2'])),
        ('Escape string that goes on in the next line', dict(
            sql="SELECT E'a'\n'b\\'; c'; SELECT E'a' -- d'\r\n -- e\n\t'\\';'"
                "\n'\\'; f'; SELECT 2",
            expected=["SELECT E'a'\n'b\\'; c'",
                      "SELECT E'a' -- d'\r\n -- e\n\t'\\';'\n'\\'; f'",
                      'SELECT 2'])),
        ('Strings that do not go on from an escape string', dict(
            sql="SELECT E'a', '\\'; SELECT E'a',\n'\\'; SELECT 'a'\n'\\'; "
                "SELECT 2",
            expected=["SELECT E'a', '\\'", "SELECT E'a',\n'\\'",
                      "SELECT 'a'\n'\\'", 'SELECT 2'])),
        ('A name that ends in e before a string', dict(
            sql=r"SELECT date'2020-01-01', type'\'; SELECT 2",
            expected=[r"SELECT date'2020-01-01', type'\'", 'SELECT 2'])),
        ('Quoted name', dict(
            sql='SELECT 1 AS "a;""b;"; SELECT 2',
            expected=['SELECT 1 AS "a;""b;"', 'SELECT 2'])),
        ('Dollar quotes', dict(
            sql='DO $x$ BEGIN PERFORM $$;$$; END $x$; SELECT $$;$$; SELECT 2',
            expected=['DO $x$ BEGIN PERFORM $$;$$; END $x$',
                      'SELECT $$;$$', 'SELECT 2'])),
        ('Dollar quotes with a tag that is not ASCII', dict(
            sql='SELECT $a\u0301$ ; a $a\u0301$; SELECT $\u20ac$ ; '
                '$\u20ac$; SELECT 2',
            expected=['SELECT $a\u0301$ ; a $a\u0301$',
                      'SELECT $\u20ac$ ; $\u20ac$', 'SELECT 2'])),
        ('Names that are not ASCII before a dollar sign', dict(
            sql='SELECT a\u0301$b$ FROM t; SELECT 1 AS a\xa0$b$; SELECT 2',
            expected=['SELECT a\u0301$b$ FROM t', 'SELECT 1 AS a\xa0$b$',
                      'SELECT 2'])),
        ('A no-break space is part of a name', dict(
            sql='SELECT 1 AS a\xa0; SELECT 2',
            expected=['SELECT 1 AS a\xa0', 'SELECT 2'])),
        ('Dollar signs that are not quotes', dict(
            sql='SELECT a$b$ FROM t; SELECT $1; SELECT c$b$',
            expected=['SELECT a$b$ FROM t', 'SELECT $1', 'SELECT c$b$'])),
        ('Operators that start a comment elsewhere', dict(
            sql="SELECT 5 # 3; SELECT j #> '{a}' FROM t; SELECT 2",
            expected=['SELECT 5 # 3', "SELECT j #> '{a}' FROM t",
                      'SELECT 2'])),
        ('Parentheses', dict(
            sql='CREATE RULE r AS ON DELETE TO t DO ALSO (DELETE FROM u; '
                'DELETE FROM v); SELECT 2',
            expected=['CREATE RULE r AS ON DELETE TO t DO ALSO (DELETE FROM '
                      'u; DELETE FROM v)', 'SELECT 2'])),
        ('Transaction', dict(
            sql='BEGIN; DELETE FROM t; COMMIT; SELECT 1; END',
            expected=['BEGIN', 'DELETE FROM t', 'COMMIT', 'SELECT 1',
                      'END'])),
        ('Body of a function in SQL', dict(
            sql='CREATE OR REPLACE FUNCTION f() RETURNS int BEGIN ATOMIC '
                'SELECT CASE WHEN true THEN 1 END; SELECT 2; END; SELECT 3; '
                'DELETE FROM t',
            expected=['CREATE OR REPLACE FUNCTION f() RETURNS int BEGIN '
                      'ATOMIC SELECT CASE WHEN true THEN 1 END; SELECT 2; '
                      'END', 'SELECT 3', 'DELETE FROM t'])),
        ('Function with a name like the start of a body', dict(
            sql='CREATE FUNCTION begin.atomic() RETURNS int LANGUAGE sql AS '
                '$$SELECT 1$$; SELECT 2; CREATE FUNCTION a.begin . /* c */ '
                'atomic() RETURNS int LANGUAGE sql AS $$SELECT 1$$; SELECT 3',
            expected=['CREATE FUNCTION begin.atomic() RETURNS int LANGUAGE '
                      'sql AS $$SELECT 1$$', 'SELECT 2',
                      'CREATE FUNCTION a.begin . /* c */ atomic() RETURNS int '
                      'LANGUAGE sql AS $$SELECT 1$$', 'SELECT 3'])),
        ('Function with such a name and a body in SQL', dict(
            sql='CREATE FUNCTION begin.atomic() RETURNS s.begin BEGIN /* c */ '
                'ATOMIC SELECT 1; END; SELECT 2',
            expected=['CREATE FUNCTION begin.atomic() RETURNS s.begin BEGIN '
                      '/* c */ ATOMIC SELECT 1; END', 'SELECT 2'])),
        ('Setting of a function with such values', dict(
            sql='CREATE FUNCTION f() RETURNS int LANGUAGE sql SET search_path '
                '= begin, atomic AS $$SELECT 1$$; SELECT 2',
            expected=['CREATE FUNCTION f() RETURNS int LANGUAGE sql SET '
                      'search_path = begin, atomic AS $$SELECT 1$$',
                      'SELECT 2'])),
        ('Names like keywords in the body of a function', dict(
            sql='CREATE PROCEDURE p() BEGIN ATOMIC SELECT t.end, t.case FROM '
                't; SELECT 1 AS end, 2 AS case; SELECT 3; END; SELECT 4',
            expected=['CREATE PROCEDURE p() BEGIN ATOMIC SELECT t.end, t.case '
                      'FROM t; SELECT 1 AS end, 2 AS case; SELECT 3; END',
                      'SELECT 4'])),
        ('Function in the body of another', dict(
            sql='CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT 0; '
                'CREATE FUNCTION g() RETURNS int BEGIN ATOMIC SELECT CASE '
                'WHEN true THEN 1 END; END; SELECT 2; END; SELECT 3; SELECT 4',
            expected=['CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT 0; '
                      'CREATE FUNCTION g() RETURNS int BEGIN ATOMIC SELECT '
                      'CASE WHEN true THEN 1 END; END; SELECT 2; END',
                      'SELECT 3', 'SELECT 4'])),
        ('Column and alias like the start of a body, in a body', dict(
            sql='CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT 0; '
                'SELECT begin atomic FROM t; END; SELECT 2',
            expected=['CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT 0; '
                      'SELECT begin atomic FROM t; END', 'SELECT 2'])),
        ('Column named as before the END of a CASE, in a body', dict(
            sql='CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT CASE '
                'WHEN true THEN t.as END AS end FROM t; END; SELECT 2',
            expected=['CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT '
                      'CASE WHEN true THEN t.as END AS end FROM t; END',
                      'SELECT 2'])),
        ('Bare case alias on a column named as', dict(
            sql='CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT t.as '
                'case FROM t; END; SELECT 2',
            expected=['CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT '
                      't.as case FROM t; END', 'SELECT 2'])),
        ('Bare end alias on a column named as', dict(
            sql='CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT t.as '
                '/* alias */ end FROM t; END; SELECT 2',
            expected=['CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT '
                      't.as /* alias */ end FROM t; END', 'SELECT 2'])),
        ('Qualified as in a CASE condition and nested result', dict(
            sql='CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT CASE '
                'WHEN t.as = 1 THEN CASE WHEN true THEN t.as END END FROM '
                't; END; SELECT 2',
            expected=['CREATE FUNCTION f() RETURNS int BEGIN ATOMIC SELECT '
                      'CASE WHEN t.as = 1 THEN CASE WHEN true THEN t.as END '
                      'END FROM t; END', 'SELECT 2'])),
        ('BEGIN and END elsewhere', dict(
            sql='CREATE TABLE e("end" int, begin int); SELECT CASE WHEN true '
                'THEN 1 END; SELECT 2',
            expected=['CREATE TABLE e("end" int, begin int)',
                      'SELECT CASE WHEN true THEN 1 END', 'SELECT 2'])),
        ('Quotes and comments without an end', dict(
            sql="SELECT 1; SELECT 'a; SELECT 2",
            expected=['SELECT 1', "SELECT 'a; SELECT 2"])),
        ('Comment without an end', dict(
            sql='SELECT 1; SELECT 2 /* ; SELECT 3',
            expected=['SELECT 1', 'SELECT 2 /* ; SELECT 3'])),
        ('Positions', dict(
            sql='SELECT 1;\r\n\r\n-- c\r\nSELECT 2;  SELECT 3\n;\n\nSELECT 4',
            expected=['SELECT 1', '-- c\r\nSELECT 2', 'SELECT 3',
                      'SELECT 4'], lines=[1, 3, 4, 7])),
    ]

    def runTest(self):
        statements = split_statements(
            self.sql, getattr(self, 'standard_strings', True))
        self.assertEqual([s['sql'] for s in statements], self.expected)
        for statement in statements:
            self.assertTrue(
                self.sql.startswith(statement['sql'], statement['start']))
        if hasattr(self, 'lines'):
            self.assertEqual([s['start_line'] for s in statements],
                             self.lines)


class IsExplainableTest(BaseTestGenerator):
    """Check which statements EXPLAIN gives the plan of."""

    scenarios = [
        (sql, dict(sql=sql, expected=expected)) for expected, statements in (
            (True, (
                'SELECT 1', 'insert into t values (1)', 'UPDATE t SET a = 1',
                'DELETE FROM t', 'MERGE INTO t USING u ON true',
                'VALUES (1)', 'TABLE t', 'EXECUTE p(1)',
                '(SELECT 1) UNION SELECT 2', '/* c */ SELECT 1',
                'WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d',
                'DECLARE c CURSOR FOR SELECT 1',
                'CREATE TABLE t AS SELECT 1',
                'CREATE LOCAL TEMP TABLE IF NOT EXISTS t (a) AS SELECT 1',
                'CREATE TEMPORARY TABLE t AS SELECT 1',
                'CREATE GLOBAL TEMP TABLE t AS SELECT 1',
                'CREATE UNLOGGED TABLE s.t AS (SELECT 1)',
                'CREATE MATERIALIZED VIEW v AS SELECT 1',
                'CREATE MATERIALIZED VIEW IF NOT EXISTS v AS SELECT 1')),
            (False, (
                'CREATE TABLE t (a int, b int GENERATED ALWAYS AS (1) '
                'STORED)', 'CREATE TABLE "as" (a int)',
                'CREATE VIEW v AS SELECT 1', 'CREATE VIEW s.table AS SELECT 1',
                'CREATE VIEW "v" AS TABLE t',
                'CREATE FUNCTION s.table() RETURNS int LANGUAGE sql AS $$ $$',
                'CREATE FUNCTION "f"() RETURNS TABLE (a int) LANGUAGE sql '
                'AS $$ $$',
                'REFRESH MATERIALIZED VIEW v',
                'CREATE FUNCTION f() RETURNS int LANGUAGE sql AS $$ $$',
                'DROP TABLE t', 'SET a = 1', 'SHOW a', 'VACUUM', 'ANALYZE t',
                'COPY t TO STDOUT', 'DO $$ $$', 'CALL p()', 'NOTIFY a',
                'BEGIN', 'COMMIT', 'EXPLAIN SELECT 1', '"select"')))
        for sql in statements
    ]

    def runTest(self):
        words = split_statements(self.sql)[0]['words']
        self.assertIs(is_explainable(words), self.expected)
