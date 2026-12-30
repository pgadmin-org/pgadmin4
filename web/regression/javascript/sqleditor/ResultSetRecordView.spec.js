/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The Single Record View drives the selection of the hidden grid, which is
// what Copy and Delete work on, so it must always be the viewed row only.

jest.mock('sources/url_for', () => ({
  __esModule: true,
  default: jest.fn((endpoint) => `/mock/${endpoint}`),
}));

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', () => {
  const React = require('react');
  return {
    QueryToolContext: React.createContext(null),
    QueryToolConnectionContext: React.createContext(null),
    QueryToolEventsContext: React.createContext(null),
  };
});

jest.mock('../../../pgadmin/static/js/components/ReactCodeMirror', () => ({
  __esModule: true,
  default: ({ value }) => value,
}));

jest.mock('../../../pgadmin/static/js/components/JsonEditor', () => ({
  __esModule: true,
  default: () => null,
}));

// ResultSet.jsx pulls in the map and chart viewers, which this test never
// renders and whose ESM-only dependencies Jest cannot load.
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GeometryViewer', () => ({
  GeometryViewer: () => null,
}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GraphVisualiser', () => ({
  GraphVisualiser: () => null,
}));

// Stands in for the grid, only exposing its selection.
let mockGridProps;
const mockScrollToCell = jest.fn();
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolDataGrid', () => ({
  __esModule: true,
  default: (props) => {
    mockGridProps = props;
    if(props.gridRef) {
      props.gridRef.current = {
        setActivePosition: ({ idx, rowIdx }) => props.onSelectedCellChange([props.rows[rowIdx], { ...props.columns[idx - 1], idx }]),
        scrollToCell: mockScrollToCell,
      };
    }
    return null;
  },
  getGridSizes: () => ({ fontSize: 12 }),
  GRID_ROW_SELECT_KEY: 'select-row',
}));

import React from 'react';
import axios from 'axios';
import MockAdapter from 'axios-mock-adapter';
import { render, fireEvent, screen } from '@testing-library/react';
import Theme from 'sources/Theme';
import EventBus from '../../../pgadmin/static/js/helpers/EventBus';
import { LayoutDockerContext } from '../../../pgadmin/static/js/helpers/Layout';
import { PgAdminProvider } from '../../../pgadmin/static/js/PgAdminProvider';
import { QueryToolContext, QueryToolEventsContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { ResultSet, ResultSetUtils } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet';
import * as Toolbar from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSetToolbar';
import { QUERY_TOOL_EVENTS } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolConstants';

const PK = new ResultSetUtils({}, {}, 1, true).clientPK;
const columns = [
  { key: 'id', name: 'id', display_name: 'id', display_type: 'integer', cell: 'number', pos: 0, table_oid: 100, table_column: 1 },
  { key: 'calc', name: 'calc', display_name: 'calc', display_type: 'integer', cell: 'number', pos: 1, table_oid: 0, table_column: 0 },
];
const makeRows = (count) => Array.from({ length: count }, (_v, i) => ({ id: i + 1, calc: 0, [PK]: String(i + 1) }));

describe('ResultSet Single Record View', () => {
  let eventBus, dataChanges, commentsSpy, spies, networkMock;

  // The event bus calls the listeners asynchronously.
  const fire = (...args) => React.act(async () => {
    eventBus.fireEvent(...args);
    await new Promise((resolve) => { setTimeout(resolve, 0); });
  });

  beforeEach(() => {
    // For the LLM status fetched on mount.
    networkMock = new MockAdapter(axios);
    networkMock.onGet().reply(200, {});
  });

  const renderResult = async (rows) => {
    const startSpy = jest.spyOn(ResultSetUtils.prototype, 'startExecution').mockResolvedValue(true);
    const pollSpy = jest.spyOn(ResultSetUtils.prototype, 'pollForResult').mockImplementation(async (onResults) => {
      onResults({
        can_edit: true, can_insert: true, rows_affected: 5000, primary_keys: { id: 'int4' },
        pagination: { page_size: 1000, page_no: 1, page_count: 5, rows_from: 1, rows_to: rows.length },
      }, columns, rows);
    });
    commentsSpy = jest.spyOn(ResultSetUtils.prototype, 'getColumnComments').mockResolvedValue({ id: 'The key' });
    spies = [startSpy, pollSpy, commentsSpy];
    eventBus = new EventBus();
    eventBus.registerListener(QUERY_TOOL_EVENTS.DATAGRID_CHANGED, (_dirty, store) => { dataChanges = store; });
    const queryToolCtx = {
      preferences: { sqleditor: {} },
      params: { trans_id: 1, is_query_tool: true },
      mainContainerRef: { current: document.createElement('div') },
      modal: {},
    };
    const res = render(
      <Theme>
        <PgAdminProvider value={{ Browser: { notifier: {} } }}>
          <LayoutDockerContext.Provider value={{ isTabOpen: () => false, openTab: jest.fn() }}>
            <QueryToolContext.Provider value={queryToolCtx}>
              <QueryToolEventsContext.Provider value={eventBus}>
                <ResultSet />
              </QueryToolEventsContext.Provider>
            </QueryToolContext.Provider>
          </LayoutDockerContext.Provider>
        </PgAdminProvider>
      </Theme>
    );
    await fire(QUERY_TOOL_EVENTS.EXECUTION_START, 'SELECT 1', {});
    return res;
  };

  const button = (label) => document.querySelector(`button[data-label="${label}"]`);
  const click = (label) => React.act(async () => {
    fireEvent.click(button(label));
    await new Promise((resolve) => { setTimeout(resolve, 0); });
  });
  const selected = () => Array.from(mockGridProps.selectedRows);

  afterEach(() => {
    spies.forEach((spy) => spy.mockRestore());
    networkMock.restore();
  });

  it('opens on the selected row and keeps only the viewed row selected', async () => {
    await renderResult(makeRows(3));
    React.act(() => mockGridProps.onSelectedRowsChange(new Set(['2', '3'])));
    await click('Single Record View');
    expect(button('Single Record View')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('Row 2 (2 of 3 on this page)')).toBeInTheDocument();
    expect(selected()).toEqual(['2']);
    expect(mockGridProps.hidden).toBe(true);
    await click('Next row (Right arrow)');
    expect(selected()).toEqual(['3']);
  });

  it('opens on the row of the selected cell, then on the last viewed row', async () => {
    const rows = makeRows(3);
    await renderResult(rows);
    React.act(() => mockGridProps.onSelectedCellChange([rows[1], columns[0]]));
    await click('Single Record View');
    expect(screen.getByText('Row 2 (2 of 3 on this page)')).toBeInTheDocument();
    await click('Next row (Right arrow)');
    await click('Single Record View');
    await click('Single Record View');
    expect(screen.getByText('Row 3 (3 of 3 on this page)')).toBeInTheDocument();
  });

  it('leaves the grid on the viewed row, and opens on a row clicked after that', async () => {
    const rows = makeRows(4);
    await renderResult(rows);
    React.act(() => mockGridProps.onSelectedRowsChange(new Set(['2'])));
    await click('Single Record View');
    await click('Next row (Right arrow)');
    await click('Single Record View');
    expect(selected()).toEqual([]);
    expect(mockScrollToCell).toHaveBeenLastCalledWith({ rowIdx: 2 });
    React.act(() => mockGridProps.onSelectedCellChange([rows[3], columns[1]]));
    await click('Single Record View');
    expect(screen.getByText('Row 4 (4 of 4 on this page)')).toBeInTheDocument();
  });

  it('opens on the first row of a new result', async () => {
    const rows = makeRows(3);
    await renderResult(rows);
    const cell = [rows[1], columns[0]];
    React.act(() => mockGridProps.onSelectedCellChange(cell));
    // The old grid reports its cell each time it renders, until it is replaced.
    const pollSpy = spies[1];
    const poll = pollSpy.getMockImplementation();
    pollSpy.mockImplementation(async (onResults) => {
      mockGridProps.onSelectedCellChange(cell);
      return poll(onResults);
    });
    await fire(QUERY_TOOL_EVENTS.EXECUTION_START, 'SELECT 2', {});
    await click('Single Record View');
    expect(screen.getByText('Row 1 (1 of 3 on this page)')).toBeInTheDocument();
  });

  it('keeps its callback for a new result, as the toolbar would keep the first result with it', async () => {
    const toolbar = jest.spyOn(Toolbar, 'ResultSetToolbar');
    await renderResult(makeRows(3));
    spies.push(toolbar);
    await fire(QUERY_TOOL_EVENTS.EXECUTION_START, 'SELECT 2', {});
    expect(new Set(toolbar.mock.calls.map(([props]) => props.onRecordViewToggle)).size).toBe(1);
  });

  it('filters by the selected cell only in the grid', async () => {
    const rows = makeRows(3);
    await renderResult(rows);
    const includeSpy = jest.spyOn(ResultSetUtils.prototype, 'includeFilter').mockResolvedValue({});
    const excludeSpy = jest.spyOn(ResultSetUtils.prototype, 'excludeFilter').mockResolvedValue({});
    spies.push(includeSpy, excludeSpy);
    React.act(() => mockGridProps.onSelectedCellChange([rows[1], columns[0]]));
    await click('Single Record View');
    await click('Next row (Right arrow)');
    await fire(QUERY_TOOL_EVENTS.TRIGGER_INCLUDE_EXCLUDE_FILTER, true);
    await fire(QUERY_TOOL_EVENTS.TRIGGER_INCLUDE_EXCLUDE_FILTER, false);
    expect(includeSpy).not.toHaveBeenCalled();
    expect(excludeSpy).not.toHaveBeenCalled();
    // Leaving the view moves the cell to the viewed row.
    await click('Single Record View');
    await fire(QUERY_TOOL_EVENTS.TRIGGER_INCLUDE_EXCLUDE_FILTER, true);
    expect(includeSpy).toHaveBeenCalledWith({ id: 3 });
  });

  it('selects the viewed row again once the selection is cleared', async () => {
    await renderResult(makeRows(3));
    await click('Single Record View');
    await fire(QUERY_TOOL_EVENTS.CLEAR_ROWS_SELECTED);
    expect(selected()).toEqual(['1']);
  });

  it('deletes only the viewed row after all rows of the result were selected', async () => {
    // One row on the page, so that the number of selected rows never changes.
    await renderResult(makeRows(1));
    React.act(() => mockGridProps.onSelectedRowsChange(new Set(['1'])));
    await fire(QUERY_TOOL_EVENTS.ALL_ROWS_SELECTED);
    await click('Single Record View');
    await fire(QUERY_TOOL_EVENTS.TRIGGER_DELETE_ROWS);
    expect(Object.keys(dataChanges.deleted)).toEqual(['1']);
    expect(dataChanges.delete_all).toBe(false);
  });

  it('allows adding rows only in the grid', async () => {
    await renderResult(makeRows(1));
    expect(button('Add row')).not.toBeDisabled();
    await click('Single Record View');
    expect(button('Add row')).toBeDisabled();
    expect(button('Paste')).toBeDisabled();
    await click('Single Record View');
    expect(button('Add row')).not.toBeDisabled();
  });

  it('fetches the comments only when needed and only once', async () => {
    await renderResult(makeRows(3));
    expect(commentsSpy).not.toHaveBeenCalled();
    await click('Single Record View');
    expect(screen.getByText('The key')).toBeInTheDocument();
    await click('Next row (Right arrow)');
    await click('Single Record View');
    await click('Single Record View');
    expect(commentsSpy).toHaveBeenCalledTimes(1);
  });

  it('loads the comments again after a failure', async () => {
    await renderResult(makeRows(1));
    commentsSpy.mockRejectedValueOnce(new Error('Connection lost'));
    await click('Single Record View');
    expect(screen.getByText('Comment (could not be loaded)')).toBeInTheDocument();
    expect(commentsSpy).toHaveBeenCalledTimes(1);
    expect(console.error).toHaveBeenCalledTimes(1);
    // The failure is expected here, but not by the check after each test.
    console.error.mockClear();

    const checkbox = screen.getByRole('checkbox');
    await React.act(async () => { fireEvent.click(checkbox); });
    await React.act(async () => { fireEvent.click(checkbox); });
    expect(commentsSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByText('The key')).toBeInTheDocument();
  });
});

describe('ResultSetUtils.getColumnComments', () => {
  it('maps the comments to the columns by table and column number', async () => {
    const api = { post: jest.fn().mockResolvedValue({ data: { data: [
      { table_oid: 100, table_column: 1, description: 'The key' },
      { table_oid: 100, table_column: 2, description: 'Not in the result' },
    ] } }) };
    const rsu = new ResultSetUtils(api, {}, 1, true);
    await expect(rsu.getColumnComments(columns)).resolves.toMatchObject({ id: 'The key' });
    expect(JSON.parse(api.post.mock.calls[0][1])).toEqual({ table_oids: [100] });
  });

  it('keeps the comment of a column named __proto__', async () => {
    const api = { post: jest.fn().mockResolvedValue({ data: { data: [
      { table_oid: 100, table_column: 1, description: 'Odd name' },
    ] } }) };
    const rsu = new ResultSetUtils(api, {}, 1, true);
    const comments = await rsu.getColumnComments([{ ...columns[0], key: '__proto__' }]);
    expect(Object.entries(comments)).toEqual([['__proto__', 'Odd name']]);
  });

  it('sends no request when no column comes from a table', async () => {
    const api = { post: jest.fn() };
    const rsu = new ResultSetUtils(api, {}, 1, true);
    await expect(rsu.getColumnComments([columns[1]])).resolves.toEqual({});
    expect(api.post).not.toHaveBeenCalled();
  });
});
