/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import { withTheme } from '../fake_theme';
import CodeMirror from 'sources/components/ReactCodeMirror';
import { syntaxTree } from '@codemirror/language';
import {
  handleDrop,
  handleExplorerDrop,
} from 'sources/components/ReactCodeMirror/components/Editor';
import {
  handleOsFileDragOver,
  handleEditorMouseUp,
  handleOsFileDrop,
} from 'sources/components/ReactCodeMirror/sqlFileDrop';
import { runScopeHandlers } from '@codemirror/view';
import usePreferences from '../../../pgadmin/preferences/static/js/store';
import pgAdmin from 'sources/pgadmin';
import fakePgAdmin from '../fake_pgadmin';

import { render, waitFor } from '@testing-library/react';

describe('CodeMirrorCustomEditorView', ()=>{
  const ThemedCM = withTheme(CodeMirror);
  let cmInstance, editor;

  const cmRerender = (props)=>{
    cmInstance.rerender(
      <ThemedCM
        value={'Init text'}
        className="testClass"
        currEditor={(obj) => {
          editor = obj;
        }}
        {...props}
      />
    );
  };
  beforeEach(()=>{
    cmInstance = render(
      <ThemedCM
        value={'Init text'}
        className="testClass"
        currEditor={(obj) => {
          editor = obj;
        }}
      />);
  });

  it('single query with no cursor position',()=>{
    cmRerender({value:'select * from public.actor;'});
    expect(editor.getQueryAt()).toEqual({'value': 'select * from public.actor;', 'from': 0, 'to': 27});
  });

  it('cursor within a query in multiple queries',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(20)).toEqual({'value': 'select * from public.actor;', 'from': 0, 'to': 27});
  });

  it('cursor outside the semicolon of a query in multiple queries',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(29)).toEqual({'value': 'select * from public.actor;', 'from': 0, 'to': 27});
  });

  it('cursor at the starting of a comment block',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(31)).toEqual({'value': '--rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff', 'from': 27, 'to': 107});
  });

  it('cursor inside a comment block',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(72)).toEqual({'value': '--rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff', 'from': 27, 'to': 107});
  });

  it('cursor inside a comment block`s 2nd line',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(107)).toEqual({'value': '--rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff', 'from': 27, 'to': 107});
  });

  it('cursor at the starting of a query in multiple queries',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(109)).toEqual({'value': 'select * from public.address where address_id=5;', 'from': 109, 'to': 157});
  });

  it('cursor at the next line where query ends with semicolon',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(158)).toEqual({'value': 'select * from public.address where address_id=5;', 'from': 109, 'to': 157});
  });

  it('cursor at an empty line where query is present one empty line above',()=>{
    cmRerender({value: 'select * from public.actor;    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5;\n\nselect * from public.city;\n\nselect 1;\n\n\n'});
    expect(editor.getQueryAt(198)).toEqual({'value': '', 'from': 198, 'to': 199});
  });

  it('cursor at 2nd line and query is in 2 lines',()=>{
    cmRerender({value: 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address \n\twhere address_id=5;\n\nselect * from public.city;\n\nselect 1;'});
    expect(editor.getQueryAt(141)).toEqual({'value':'select * from public.address \n\twhere address_id=5;', 'from': 108, 'to': 158});
  });

  it('cursor at the start of query and multiple queries without semicolon',()=>{
    cmRerender({value: 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5\n\nselect * from public.city\n\nselect 1'});
    expect(editor.getQueryAt(0)).toEqual({'value': 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff', 'from': 0, 'to': 106});
  });

  it('cursor at the end of query and multiple queries without semicolon',()=>{
    cmRerender({value: 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5\n\nselect * from public.city\n\nselect 1'});
    expect(editor.getQueryAt(26)).toEqual({'value': 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff', 'from': 0, 'to': 106});
  });

  it('cursor in between of a query and multiple queries without semicolon',()=>{
    cmRerender({value: 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5\n\nselect * from public.city\n\nselect 1'});
    expect(editor.getQueryAt(17)).toEqual({'value': 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff', 'from': 0, 'to': 106});
  });

  it('cursor is at a new empty line and just above it a query without semicolon',()=>{
    cmRerender({value: 'select * from public.actor    --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5\n\nselect * from public.city\n\nselect 1'});
    expect(editor.getQueryAt(156)).toEqual({'value': 'select * from public.address where address_id=5', 'from': 108, 'to': 156});
  });

  it('cursor at a empty query with semicolon',()=>{
    cmRerender({value: 'select * from public.actor;    ;  --rhhryyr select * from public.film\n--skskks\n--sksksksksks\n--sksksksksksdff\n\t\nselect * from public.address where address_id=5\n\nselect * from public.city\n\nselect 1'});
    expect(editor.getQueryAt(29)).toEqual({'value': 'select * from public.actor;', 'from': 0, 'to': 27});
  });

  it('cursor on WHERE clause with blank lines between SELECT and FROM and WHERE',()=>{
    // Query with blank lines between clauses: SELECT *\n\nFROM pg_class\n\nWHERE id = 1;
    cmRerender({value: 'SELECT *\n\nFROM pg_class\n\nWHERE id = 1;'});
    // Cursor at WHERE clause (position 25), should return full query
    expect(editor.getQueryAt(25)).toEqual({'value': 'SELECT *\n\nFROM pg_class\n\nWHERE id = 1;', 'from': 0, 'to': 38});
  });

  it('cursor on FROM clause with blank lines in query',()=>{
    // Query with blank lines between clauses
    cmRerender({value: 'SELECT *\n\nFROM pg_class\n\nWHERE id = 1;'});
    // Cursor at FROM clause (position 10), should return full query
    expect(editor.getQueryAt(10)).toEqual({'value': 'SELECT *\n\nFROM pg_class\n\nWHERE id = 1;', 'from': 0, 'to': 38});
  });

  it('cursor on condition line with WHERE on separate line',()=>{
    // Query: select *\n\nfrom pg_attribute\n\nWHERE\n\nattrelid > 3000;
    const query = 'select *\n\nfrom pg_attribute\n\nWHERE\n\nattrelid > 3000;';
    cmRerender({value: query});
    // Cursor at 'attrelid' condition (position 38), should return full query
    expect(editor.getQueryAt(38)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  it('cursor on WHERE keyword with blank lines around it',()=>{
    // Query: select *\n\nfrom pg_attribute\n\nWHERE\n\nattrelid > 3000;
    const query = 'select *\n\nfrom pg_attribute\n\nWHERE\n\nattrelid > 3000;';
    cmRerender({value: query});
    // Cursor at WHERE keyword (position 30), should return full query
    expect(editor.getQueryAt(30)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  it('EXPLAIN ANALYZE with blank lines, cursor on WHERE',()=>{
    const query = 'EXPLAIN ANALYZE SELECT *\n\nFROM pg_class\n\nWHERE oid > 1000;';
    cmRerender({value: query});
    expect(editor.getQueryAt(42)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  it('EXPLAIN with cursor on FROM clause',()=>{
    const query = 'EXPLAIN SELECT *\n\nFROM pg_class\n\nWHERE oid > 1000;';
    cmRerender({value: query});
    expect(editor.getQueryAt(18)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  it('EXPLAIN with cursor on EXPLAIN keyword returns full query across blank lines',()=>{
    const query = 'EXPLAIN SELECT *\n\nFROM pg_class\n\nWHERE oid > 1000;';
    cmRerender({value: query});
    // Cursor on EXPLAIN (position 4) — must expand past blank lines
    expect(editor.getQueryAt(4)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  it('EXPLAIN ANALYZE with cursor on SELECT returns full query',()=>{
    const query = 'EXPLAIN ANALYZE SELECT *\n\nFROM pg_class\n\nWHERE oid > 1000;';
    cmRerender({value: query});
    // Cursor on SELECT (position 16) — before any blank line
    expect(editor.getQueryAt(16)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  it('two separate queries with semicolons and blank line are not merged',()=>{
    const text = 'SELECT * FROM users;\n\nSELECT * FROM orders;';
    cmRerender({value: text});
    // Cursor on second query (position 22), should return only the second query
    expect(editor.getQueryAt(22)).toEqual({'value': 'SELECT * FROM orders;', 'from': 22, 'to': 43});
  });

  it('two separate queries without semicolons and blank line are not merged',()=>{
    const text = 'SELECT * FROM users\n\nSELECT * FROM orders';
    cmRerender({value: text});
    // Cursor on second query, should return only the second query
    expect(editor.getQueryAt(21)).toEqual({'value': 'SELECT * FROM orders', 'from': 21, 'to': 41});
  });

  describe('blank lines inside parentheses (#11148)', ()=>{
    const subquery = 'SELECT * FROM (\n  SELECT 1 AS a\n\n  UNION\n\n  SELECT 2 AS a\n) s';

    it('cursor at the start of a semicolon-less query with a blank line in a subquery returns all of it',()=>{
      cmRerender({value: subquery});
      expect(editor.getQueryAt(0)).toEqual({'value': subquery, 'from': 0, 'to': subquery.length});
    });

    it('cursor at the end of a semicolon-less query with a blank line in a subquery returns all of it',()=>{
      cmRerender({value: subquery});
      expect(editor.getQueryAt(subquery.length)).toEqual({'value': subquery, 'from': 0, 'to': subquery.length});
    });

    it('cursor on the UNION line of the subquery returns all of it',()=>{
      cmRerender({value: subquery});
      expect(editor.getQueryAt(subquery.indexOf('UNION'))).toEqual({'value': subquery, 'from': 0, 'to': subquery.length});
    });

    it('blank line inside the arguments of a function call does not split the query',()=>{
      const query = 'SELECT f(\n\n1)';
      cmRerender({value: query});
      expect(editor.getQueryAt(0)).toEqual({'value': query, 'from': 0, 'to': query.length});
      expect(editor.getQueryAt(query.length)).toEqual({'value': query, 'from': 0, 'to': query.length});
    });

    it('a query that follows one with a blank line in its parentheses is not merged into it',()=>{
      const text = 'SELECT f(\n\n1)\nFROM t\n\nSELECT 2';
      cmRerender({value: text});
      expect(editor.getQueryAt(0).value).toBe('SELECT f(\n\n1)\nFROM t');
      expect(editor.getQueryAt(text.length).value).toBe('SELECT 2');

      const withSubquery = subquery + '\n\nSELECT 99';
      cmRerender({value: withSubquery});
      expect(editor.getQueryAt(0).value).toBe(subquery);
      expect(editor.getQueryAt(withSubquery.length).value).toBe('SELECT 99');
    });

    it('EXPLAIN ANALYZE on the same line as the subquery is returned whole',()=>{
      const query = 'EXPLAIN ANALYZE ' + subquery;
      cmRerender({value: query});
      [0, query.indexOf('UNION'), query.length].forEach((pos)=>{
        expect(editor.getQueryAt(pos).value).toBe(query);
      });
    });

    it('a CTE with a blank line inside parentheses is returned whole',()=>{
      const cte = 'WITH c AS (\n  SELECT 1\n\n  UNION\n\n  SELECT 2\n)\nSELECT * FROM c';
      cmRerender({value: cte});
      [0, cte.indexOf('UNION'), cte.length].forEach((pos)=>{
        expect(editor.getQueryAt(pos).value).toBe(cte);
      });
    });

    it('INSERT VALUES with a blank line inside parentheses stays whole and apart from the next query',()=>{
      const insert = 'INSERT INTO t VALUES (1,\n\n2)';
      const text = insert + '\n\nSELECT 9';
      cmRerender({value: text});
      expect(editor.getQueryAt(0).value).toBe(insert);
      expect(editor.getQueryAt(text.length).value).toBe('SELECT 9');
    });

    it('nested parentheses and a cursor on the blank line inside them return the whole query',()=>{
      const query = 'SELECT * FROM (\n  SELECT * FROM (\n    SELECT 1\n\n    UNION\n\n    SELECT 2\n  ) a\n) b';
      cmRerender({value: query});
      expect(editor.getQueryAt(0).value).toBe(query);
      expect(editor.getQueryAt(query.length).value).toBe(query);
      expect(editor.getQueryAt(query.indexOf('\n\n') + 1).value).toBe(query);
    });

    it('parentheses that the parser pairs across a semicolon do not join two statements',()=>{
      // Dollar quoting is off in the dialect, so the ( and ) inside the
      // two strings are read as one pair of parentheses.
      const first = 'SELECT ' + '$' + '$(' + '$' + '$ AS a;';
      const second = 'SELECT ' + '$' + '$)' + '$' + '$ AS b;';
      const text = first + '\n\n' + second;
      cmRerender({value: text});
      expect(editor.getQueryAt(text.length).value).toBe(second);
      expect(editor.getQueryAt(text.lastIndexOf('SELECT')).value).toBe(second);
      expect(editor.getQueryAt(0).value).toBe(first);
    });

    it('a semicolon inside a string in parentheses does not stop a blank line being kept inside them',()=>{
      const query = 'SELECT f(\';\',\n\n1)';
      cmRerender({value: query});
      expect(editor.getQueryAt(0).value).toBe(query);
      expect(editor.getQueryAt(query.length).value).toBe(query);
    });

    it('a cursor after a blank line inside parentheses still gets the rest of the statement',()=>{
      const query = 'SELECT max(\n\nn)\n\nFROM generate_series(1, 3) AS n;';
      cmRerender({value: query});
      expect(editor.getQueryAt(query.indexOf('n)')).value).toBe(query);
      expect(editor.getQueryAt(query.indexOf('FROM')).value).toBe(query);
    });

    it('queries with balanced parentheses still split at a blank line',()=>{
      const text = 'SELECT count(*) FROM a\n\nSELECT max(x) FROM b';
      cmRerender({value: text});
      expect(editor.getQueryAt(0).value).toBe('SELECT count(*) FROM a');
      expect(editor.getQueryAt(text.length).value).toBe('SELECT max(x) FROM b');
    });

    it('an unclosed parenthesis does not pull the rest of the script into the query',()=>{
      const text = 'SELECT (1\n\nSELECT 2';
      cmRerender({value: text});
      expect(editor.getQueryAt(text.length)).toEqual({'value': 'SELECT 2', 'from': 11, 'to': text.length});
    });

    it('parentheses inside strings, quoted names and comments are ignored',()=>{
      [
        ['SELECT \'(\' AS a\n\nSELECT \')\' AS b', 'SELECT \')\' AS b'],
        ['SELECT "a(" FROM t\n\nSELECT ")" FROM u', 'SELECT ")" FROM u'],
        ['/* ( */ SELECT 1\n\nSELECT 2 /* ) */', 'SELECT 2'],
      ].forEach(([text, second])=>{
        cmRerender({value: text});
        const res = editor.getQueryAt(text.lastIndexOf('SELECT'));
        expect(res.value).toBe(second);
      });
    });

    it('a blank line inside parentheses of a later statement does not affect the first',()=>{
      const text = 'SELECT 1;\n\nSELECT (2\n\n+ 3);';
      cmRerender({value: text});
      expect(editor.getQueryAt(0).value).toBe('SELECT 1;');
      expect(editor.getQueryAt(text.indexOf('+ 3')).value).toBe('SELECT (2\n\n+ 3);');
    });
  });

  it('comment block between queries does not expand into adjacent query',()=>{
    const text = 'SELECT 1;\n\n-- This is a comment\n\nSELECT 2;';
    cmRerender({value: text});
    // Cursor on comment (position 12), should return only the comment
    expect(editor.getQueryAt(12)).toEqual({'value': '-- This is a comment', 'from': 11, 'to': 32});
  });

  it('first query is not expanded into second when cursor on first',()=>{
    const text = 'SELECT * FROM users;\n\nSELECT * FROM orders;';
    cmRerender({value: text});
    // Cursor on first query, should return only the first query
    expect(editor.getQueryAt(5)).toEqual({'value': 'SELECT * FROM users;', 'from': 0, 'to': 20});
  });

  it('cursor on blank line between clauses returns nearest query above',()=>{
    // Cursor exactly on the blank line (position 9 = second \n).
    // Blank line is a separator — returns the clause above it.
    const text = 'SELECT *\n\nFROM pg_class\n\nWHERE id = 1;';
    cmRerender({value: text});
    expect(editor.getQueryAt(9)).toEqual({'value': 'SELECT *', 'from': 0, 'to': 9});
  });

  it('single-line EXPLAIN without blank lines',()=>{
    // Regression guard: simple EXPLAIN must still work
    const query = 'EXPLAIN SELECT * FROM pg_class;';
    cmRerender({value: query});
    expect(editor.getQueryAt(10)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  it('multiple consecutive blank lines between clauses',()=>{
    // 3 blank lines between SELECT and FROM
    const query = 'SELECT *\n\n\n\nFROM pg_class;';
    cmRerender({value: query});
    expect(editor.getQueryAt(12)).toEqual({'value': query, 'from': 0, 'to': query.length});
  });

  // ----------------------------------------------------------------
  // Diagnostic: verify Lezer Statement node boundaries for key cases
  // ----------------------------------------------------------------

  function getStatementNodes(editorView) {
    const tree = syntaxTree(editorView.state);
    const stmts = [];
    tree.iterate({
      enter: (node) => {
        if (node.type.name === 'Statement') {
          stmts.push({ from: node.from, to: node.to });
        }
      }
    });
    return stmts;
  }

  it('parser: single query with blank lines between clauses is one Statement',()=>{
    cmRerender({value: 'SELECT *\n\nFROM pg_class\n\nWHERE id = 1;'});
    const stmts = getStatementNodes(editor);
    // Must be a single Statement spanning the entire query
    expect(stmts.length).toBe(1);
    expect(stmts[0].from).toBe(0);
    expect(stmts[0].to).toBe(38);
  });

  it('parser: two queries with semicolons are separate Statements',()=>{
    cmRerender({value: 'SELECT 1;\n\nSELECT 2;'});
    const stmts = getStatementNodes(editor);
    // Must be two separate Statements
    expect(stmts.length).toBe(2);
    // Statement 1 must NOT extend into Statement 2's range
    expect(stmts[0].to).toBeLessThanOrEqual(stmts[1].from);
  });

  it('parser: two queries without semicolons — verify Statement layout',()=>{
    cmRerender({value: 'SELECT * FROM users\n\nSELECT * FROM orders'});
    const stmts = getStatementNodes(editor);
    // Parser may merge (1 Statement) or separate (2 Statements) — both
    // are handled by _needsExpansion.  Pin down the exact current behavior
    // so a parser update is noticed.
    expect([1, 2]).toContain(stmts.length);
    if (stmts.length === 1) {
      expect(stmts[0].from).toBe(0);
      expect(stmts[0].to).toBe(41);
    }
  });

  it('parser: EXPLAIN SELECT is one Statement',()=>{
    cmRerender({value: 'EXPLAIN ANALYZE SELECT *\n\nFROM pg_class\n\nWHERE oid > 1000;'});
    const stmts = getStatementNodes(editor);
    expect(stmts.length).toBe(1);
    expect(stmts[0].from).toBe(0);
  });

  it('parser: Lezer iterate is inclusive at Statement boundary',()=>{
    // Verify: tree.iterate({from: stmt1End}) DOES visit Statement 1
    // (Lezer boundaries are inclusive).  Our _needsExpansion guards
    // against this with an additional node.to > startPos check.
    cmRerender({value: 'SELECT 1;\n\nSELECT 2;'});
    const tree = syntaxTree(editor.state);
    const stmts = getStatementNodes(editor);
    const stmt1End = stmts[0].to;

    // Raw iterate at stmt1End DOES see Statement 1 (Lezer is inclusive)
    let seenStmt1AtBoundary = false;
    tree.iterate({
      from: stmt1End,
      to: stmt1End + 10,
      enter: (node) => {
        if (node.type.name === 'Statement' && node.from === stmts[0].from) {
          seenStmt1AtBoundary = true;
        }
      }
    });
    expect(seenStmt1AtBoundary).toBe(true);  // Lezer IS inclusive

    // But _needsExpansion must NOT treat this as needing expansion.
    // The query at Statement 2's position should return only Statement 2.
    const stmt2Start = stmts[1].from;
    const result = editor.getQueryAt(stmt2Start);
    expect(result.value).toBe('SELECT 2;');
  });

  it('query starting exactly at previous Statement boundary is not expanded',()=>{
    // Edge case: cursor right after the previous Statement.
    // _needsExpansion must not fire because the previous Statement
    // does not straddle (contain) startPos.
    cmRerender({value: 'SELECT 1;\nSELECT 2;'});
    const stmts = getStatementNodes(editor);
    expect(stmts.length).toBe(2);
    // Cursor on second query — must return only the second query
    const result = editor.getQueryAt(stmts[1].from);
    expect(result.value).toBe('SELECT 2;');
    // from may include the preceding newline (trimmed from value)
    expect(result.to).toBe(stmts[1].to);
  });


  it('Mod-Shift-D duplicates the current line',()=>{
    cmRerender({value: 'select 1;\nselect 2;'});
    editor.dispatch({selection: {anchor: 0}});
    // jsdom does not report a Mac platform, so Mod is Ctrl here.
    const handled = runScopeHandlers(editor, new KeyboardEvent('keydown', {
      key: 'D', code: 'KeyD', keyCode: 68, ctrlKey: true, shiftKey: true,
    }), 'editor');
    expect(handled).toBe(true);
    expect(editor.state.doc.toString()).toEqual('select 1;\nselect 1;\nselect 2;');
  });

  it('Mod-Shift-D duplicates every line in the selection',()=>{
    cmRerender({value: 'select 1;\nselect 2;\nselect 3;'});
    editor.dispatch({selection: {anchor: 0, head: 12}});
    runScopeHandlers(editor, new KeyboardEvent('keydown', {
      key: 'D', code: 'KeyD', keyCode: 68, ctrlKey: true, shiftKey: true,
    }), 'editor');
    expect(editor.state.doc.toString()).toEqual(
      'select 1;\nselect 2;\nselect 1;\nselect 2;\nselect 3;');
  });

  // Outside a dialog, Mod-Enter keeps CodeMirror's default insertBlankLine,
  // which the Query Tool relies on unless a shortcut of its own claims the
  // key. Inside a dialog it saves instead, so must not edit the text (#7167).
  it('Mod-Enter inserts a blank line outside a dialog',()=>{
    cmRerender({value: 'select 1;'});
    editor.dispatch({selection: {anchor: 9}});
    runScopeHandlers(editor, new KeyboardEvent('keydown', {
      key: 'Enter', code: 'Enter', keyCode: 13, ctrlKey: true,
    }), 'editor');
    expect(editor.state.doc.toString()).toEqual('select 1;\n');
  });

  it('Mod-Enter leaves the text alone inside a dialog',()=>{
    cmInstance.rerender(
      <div data-save-on-mod-enter>
        <ThemedCM value={'select 1;'} currEditor={(obj) => { editor = obj; }} />
      </div>
    );
    editor.dispatch({selection: {anchor: 9}});
    const handled = runScopeHandlers(editor, new KeyboardEvent('keydown', {
      key: 'Enter', code: 'Enter', keyCode: 13, ctrlKey: true,
    }), 'editor');
    expect(handled).toBe(true);
    expect(editor.state.doc.toString()).toEqual('select 1;');
  });

  // Electron focuses the menu bar on an Alt release when the last Alt
  // keydown was left unhandled, so the editor cancels the (auto-repeated)
  // Alt keydowns that follow an Alt+click until Alt is released. #7773
  describe.each([
    ['plain Alt press', [], false],
    ['Alt held after Alt+click', ['altMouseDown'], true],
    ['Alt held after a click without Alt', ['mouseDown'], false],
    ['Alt pressed again after release', ['altMouseDown', 'altUp'], false],
    ['Alt pressed again after blur', ['altMouseDown', 'blur'], false],
  ])('Alt keydown with %s', (_label, steps, prevented)=>{
    it(`is ${prevented ? '' : 'not '}cancelled`, ()=>{
      const dom = editor.contentDOM;
      const actions = {
        altMouseDown: ()=>dom.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, altKey: true})),
        mouseDown: ()=>dom.dispatchEvent(new MouseEvent('mousedown', {bubbles: true})),
        altUp: ()=>dom.dispatchEvent(new KeyboardEvent('keyup', {bubbles: true, key: 'Alt'})),
        blur: ()=>dom.dispatchEvent(new FocusEvent('blur')),
      };
      steps.forEach((s)=>actions[s]());
      const keydown = new KeyboardEvent('keydown', {
        bubbles: true, cancelable: true, key: 'Alt', altKey: true, repeat: true,
      });
      dom.dispatchEvent(keydown);
      expect(keydown.defaultPrevented).toBe(prevented);
    });
  });

  describe('replaceSelection', ()=>{
    it('keeps the replaced selection selected', ()=>{
      cmRerender({value: 'select 1;'});
      editor.dispatch({selection: {anchor: 0, head: 6}});

      editor.replaceSelection('SELECT DISTINCT');

      expect(editor.getValue()).toBe('SELECT DISTINCT 1;');
      expect(editor.getSelection()).toBe('SELECT DISTINCT');
    });

    it('leaves the caret after the inserted text at a collapsed cursor', ()=>{
      cmRerender({value: 'SELECT 1;'});
      editor.dispatch({selection: {anchor: 9}});

      editor.replaceSelection(' SELECT 2;');

      expect(editor.getValue()).toBe('SELECT 1; SELECT 2;');
      expect(editor.state.selection.main.empty).toBe(true);
      expect(editor.state.selection.main.head).toBe(editor.getValue().length);
    });

    it('replaces a selection with shorter text without throwing', ()=>{
      const query = 'SELECT * FROM public.actor;';
      cmRerender({value: query});
      editor.dispatch({selection: {anchor: 0, head: query.length}});

      expect(()=>editor.replaceSelection('SELECT 1;')).not.toThrow();
      expect(editor.getValue()).toBe('SELECT 1;');
      expect(editor.getSelection()).toBe('SELECT 1;');
    });

    it('maps CRLF text to the document line separator', ()=>{
      cmRerender({value: ''});

      editor.replaceSelection('a\r\nb');

      expect(editor.getValue()).toBe('a\nb');
      expect(editor.state.selection.main.head).toBe(3);
    });
  });
  describe('SQL file drop preferences', ()=>{
    let getPrefsSpy;
    /* Remount so mount-time drop/caret handlers pick up sqlFileDrop wiring. */
    const cmRerenderSql = (props)=>{
      cmInstance.unmount();
      cmInstance = render(
        <ThemedCM
          value={'Init text'}
          className="testClass"
          currEditor={(obj) => {
            editor = obj;
          }}
          sqlFileDrop={true}
          {...props}
        />
      );
    };

    beforeEach(()=>{
      getPrefsSpy = jest.spyOn(usePreferences.getState(), 'getPreferencesForModule');
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'replace' });
      pgAdmin.Browser = fakePgAdmin.Browser;
      pgAdmin.Browser.notifier.showModal = jest.fn();
      cmRerenderSql({value: 'Init text'});
    });

    afterEach(()=>{
      getPrefsSpy?.mockRestore();
    });

    it('replaces editor content when a file is dropped', async ()=>{
      cmRerenderSql({value: 'select * from old_query;'});
      const fileContent = 'select * from dropped_file;';
      const file = new File([fileContent], 'test.sql', { type: 'text/plain' });
      const event = {
        dataTransfer: {
          files: [file],
          getData: jest.fn().mockReturnValue(''),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(event.preventDefault).toHaveBeenCalled();
      expect(event.stopPropagation).toHaveBeenCalled();

      await waitFor(() => {
        expect(editor.getValue()).toBe(fileContent);
      });
    });

    it('replaces editor content when Files type is present without a FileList', ()=>{
      cmRerenderSql({value: 'select * from old_query;'});
      const fileContent = 'select * from dropped_file;';
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(event.preventDefault).toHaveBeenCalled();
      expect(editor.getValue()).toBe(fileContent);
    });

    it('leaves editor unchanged when Files type has no File and no text payload', ()=>{
      const existing = 'select * from old_query;';
      cmRerenderSql({value: existing});
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files'],
          getData: jest.fn().mockReturnValue(''),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(event.preventDefault).toHaveBeenCalled();
      expect(editor.getValue()).toBe(existing);
    });

    it('leaves editor unchanged when dropped file content looks binary', async ()=>{
      const existing = 'select * from old_query;';
      cmRerenderSql({value: existing});
      /* Two control chars — same heuristic as @codemirror/view handlers.drop. */
      const binaryContent = 'PK\x00\x01binary-garbage';
      const file = new File([binaryContent], 'archive.zip', { type: 'application/zip' });
      const event = {
        dataTransfer: {
          files: [file],
          getData: jest.fn().mockReturnValue(''),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      /* Wait until a parallel read finishes so onload has had a chance to run. */
      await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = resolve;
        reader.onerror = reject;
        reader.readAsText(file);
      });
      expect(editor.getValue()).toBe(existing);
    });

    it('leaves editor unchanged when Files text payload looks binary', ()=>{
      const existing = 'select * from old_query;';
      cmRerenderSql({value: existing});
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue('x\x00\x01y'),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(editor.getValue()).toBe(existing);
    });

    it('does not use preference replace path for explorer-only drops', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'replace' });
      cmRerender({value: 'select  from t;', sqlFileDrop: false});
      const dropPos = 7;
      const dropDetails = {
        text: 'public.actor',
        cur: { from: 12, to: 12 },
      };
      jest.spyOn(editor, 'posAtCoords').mockReturnValue(dropPos);
      const event = {
        dataTransfer: {
          files: [],
          getData: jest.fn().mockReturnValue(JSON.stringify(dropDetails)),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
        clientX: 40,
        clientY: 40,
      };

      expect(handleExplorerDrop(event, editor)).toBe(true);
      expect(editor.getValue()).toBe('select public.actor from t;');
      expect(handleOsFileDrop(event, editor)).toBe(false);
    });

    it('merges file content at the active caret when preference is merge', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'merge' });
      cmRerenderSql({value: 'select  from t;'});
      editor.dispatch({ selection: { anchor: 7, head: 7 } });
      handleEditorMouseUp({}, editor);
      const fileContent = 'public.actor';
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(editor.getValue()).toBe('select public.actor from t;');
      expect(pgAdmin.Browser.notifier.showModal).not.toHaveBeenCalled();
    });

    it('merges at the clicked caret even if drag moved the selection to the start', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'merge' });
      cmRerenderSql({value: 'select  from t;'});
      editor.dispatch({ selection: { anchor: 7, head: 7 } });
      handleEditorMouseUp({}, editor);
      /* Chromium moves the contenteditable caret under the mouse while dragging. */
      handleOsFileDragOver({
        dataTransfer: { types: ['Files'], files: [] },
        preventDefault: jest.fn(),
      }, editor);
      editor.dispatch({ selection: { anchor: 0, head: 0 } });
      const fileContent = 'public.actor';
      expect(handleDrop({
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      }, editor)).toBe(true);
      expect(editor.getValue()).toBe('select public.actor from t;');
    });

    it('merges file content at caret near the end of the document', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'merge' });
      cmRerenderSql({value: 'select 1;'});
      const endPos = editor.state.doc.length;
      editor.dispatch({ selection: { anchor: endPos, head: endPos } });
      handleEditorMouseUp({}, editor);
      const fileContent = '\nselect 2;';
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(editor.getValue()).toBe('select 1;' + fileContent);

      editor.dispatch({ selection: { anchor: 7, head: 7 } });
      handleEditorMouseUp({}, editor);
      const secondEvent = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue('x'),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };
      expect(handleDrop(secondEvent, editor)).toBe(true);
      expect(editor.getValue()).toBe('select x1;' + fileContent);
    });

    it('merges Windows CRLF file content at end without selection RangeError', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'merge' });
      cmRerenderSql({value: 'select 1;'});
      const endPos = editor.state.doc.length;
      editor.dispatch({ selection: { anchor: endPos, head: endPos } });
      handleEditorMouseUp({}, editor);
      /* CRLF string length > CodeMirror Text length — old code used
       * pos + value.length and threw "Selection points outside of document". */
      const fileContent = '\r\nselect 2;\r\nselect 3;';
      expect(handleDrop({
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      }, editor)).toBe(true);
      expect(editor.getValue()).toContain('select 1;');
      expect(editor.getValue()).toContain('select 2;');
      expect(editor.getValue()).toContain('select 3;');
      expect(editor.state.selection.main.head).toBe(editor.state.doc.length);
    });

    it('asks what to do when preference is ask and editor has content', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'ask' });
      cmRerenderSql({value: 'select * from old_query;'});
      const fileContent = 'select * from dropped_file;';
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(editor.getValue()).toBe('select * from old_query;');
      expect(pgAdmin.Browser.notifier.showModal).toHaveBeenCalled();

      const modalContent = pgAdmin.Browser.notifier.showModal.mock.calls[0][1];
      const closeModal = jest.fn();
      const content = modalContent(closeModal);
      content.props.onReplace();
      expect(editor.getValue()).toBe(fileContent);
    });

    it('applies merge when ask dialog merge is chosen', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'ask' });
      cmRerenderSql({value: 'select  from t;'});
      editor.dispatch({ selection: { anchor: 7, head: 7 } });
      handleEditorMouseUp({}, editor);
      const fileContent = 'public.actor';
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      handleDrop(event, editor);
      /* Modal focus must not change the merge position captured at drop. */
      editor.dispatch({ selection: { anchor: 0, head: 0 } });
      const modalContent = pgAdmin.Browser.notifier.showModal.mock.calls[0][1];
      modalContent(jest.fn()).props.onMerge();
      expect(editor.getValue()).toBe('select public.actor from t;');
    });

    it('replaces without asking when editor is empty even if preference is ask', ()=>{
      getPrefsSpy.mockReturnValue({ sql_file_drop_action: 'ask' });
      cmRerenderSql({value: ''});
      const fileContent = 'select * from dropped_file;';
      const event = {
        dataTransfer: {
          files: [],
          types: ['Files', 'text/plain'],
          getData: jest.fn().mockReturnValue(fileContent),
        },
        preventDefault: jest.fn(),
        stopPropagation: jest.fn(),
      };

      expect(handleDrop(event, editor)).toBe(true);
      expect(pgAdmin.Browser.notifier.showModal).not.toHaveBeenCalled();
      expect(editor.getValue()).toBe(fileContent);
    });
  });

  it('inserts tree node text at drop position', ()=>{
    cmRerender({value: 'select  from t;'});
    const dropPos = 7;
    const dropDetails = {
      text: 'public.actor',
      cur: { from: 12, to: 12 },
    };
    jest.spyOn(editor, 'posAtCoords').mockReturnValue(dropPos);
    const event = {
      dataTransfer: {
        files: [],
        getData: jest.fn().mockReturnValue(JSON.stringify(dropDetails)),
      },
      preventDefault: jest.fn(),
      stopPropagation: jest.fn(),
      clientX: 40,
      clientY: 40,
    };

    handleDrop(event, editor);

    expect(editor.getValue()).toBe('select public.actor from t;');
  });

  it('returns false for internal text drag so CodeMirror can handle it', ()=>{
    const event = {
      dataTransfer: {
        files: [],
        getData: jest.fn().mockReturnValue('plain selected text'),
      },
      preventDefault: jest.fn(),
    };

    expect(handleDrop(event, editor)).toBe(false);
    expect(event.preventDefault).not.toHaveBeenCalled();
  });

});
