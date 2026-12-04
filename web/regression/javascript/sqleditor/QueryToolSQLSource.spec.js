/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// QueryToolComponent.jsx pulls in editors and viewers that this test never
// renders, and whose ESM-only dependencies Jest cannot load.
jest.mock('../../../pgadmin/static/js/components/ReactCodeMirror', () => ({
  __esModule: true,
  default: ({ value }) => value,
}));
jest.mock('../../../pgadmin/static/js/components/JsonEditor', () => ({
  __esModule: true,
  default: () => null,
}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GeometryViewer', () => ({
  GeometryViewer: () => null,
}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GraphVisualiser', () => ({
  GraphVisualiser: () => null,
}));

import { getSQLScriptSource, shouldLoadQueryUrlOnRestore } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';

describe('getSQLScriptSource', () => {
  it.each([
    [{is_query_tool: true, query_url: '/browser/table/sql/...', restore: true}, 'restore'],
    [{is_query_tool: true, query_url: 'x', restore: false}, 'query_url'],
    [{sql_id: 'abc', restore: false}, 'sql_id'],
    [{sql_id: 'abc', restore: true}, 'restore'],
    [{is_query_tool: false, query_url: 'x'}, 'none'],
    [{}, 'none'],
  ])('selects the SQL source for %j', (params, expected) => {
    expect(getSQLScriptSource(params)).toBe(expected);
  });
});

describe('shouldLoadQueryUrlOnRestore', () => {
  it.each([
    [{is_query_tool: true, query_url: '/browser/table/sql/...'}, true],
    [{is_query_tool: 'true', query_url: '/browser/table/sql/...'}, true],
    [{is_query_tool: true, query_url: ''}, false],
    [{is_query_tool: false, query_url: '/browser/table/sql/...'}, false],
    [{}, false],
    [null, false],
  ])('decides the query_url fallback for %j', (params, expected) => {
    expect(shouldLoadQueryUrlOnRestore(params)).toBe(expected);
  });
});
