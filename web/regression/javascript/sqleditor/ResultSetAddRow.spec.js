/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// "Add row" and "Paste" put the new rows below the selected rows, so they
// must use the rows that are selected now and where those rows are shown.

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

// Stands in for the grid, only exposing its rows and selection.
let mockGridProps;
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolDataGrid', () => ({
  __esModule: true,
  default: (props) => {
    mockGridProps = props;
    return null;
  },
  getGridSizes: () => ({ fontSize: 12 }),
  GRID_ROW_SELECT_KEY: 'select-row',
}));

import React from 'react';
import axios from 'axios';
import MockAdapter from 'axios-mock-adapter';
import { render } from '@testing-library/react';
import Theme from 'sources/Theme';
import EventBus from '../../../pgadmin/static/js/helpers/EventBus';
import { LayoutDockerContext } from '../../../pgadmin/static/js/helpers/Layout';
import { PgAdminProvider } from '../../../pgadmin/static/js/PgAdminProvider';
import { QueryToolContext, QueryToolEventsContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { ResultSet, ResultSetUtils } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet';
import { QUERY_TOOL_EVENTS } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolConstants';

const PK = new ResultSetUtils({}, {}, 1, true).clientPK;
const columns = [
  { key: 'id', name: 'id', display_name: 'id', display_type: 'integer', cell: 'number', pos: 0, table_oid: 100, table_column: 1 },
];
// The grid numbers its rows from 0, as strings.
const makeRows = (count) => Array.from({ length: count }, (_v, i) => ({ id: i + 1, [PK]: String(i) }));

describe('ResultSet Add row', () => {
  let eventBus, spies, networkMock;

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

  afterEach(() => {
    spies.forEach((spy) => spy.mockRestore());
    networkMock.restore();
  });

  const renderResult = async (rows) => {
    const startSpy = jest.spyOn(ResultSetUtils.prototype, 'startExecution').mockResolvedValue(true);
    const pollSpy = jest.spyOn(ResultSetUtils.prototype, 'pollForResult').mockImplementation(async (onResults) => {
      onResults({
        can_edit: true, can_insert: true, rows_affected: rows.length, primary_keys: { id: 'int4' },
        pagination: { page_size: 1000, page_no: 1, page_count: 1, rows_from: 1, rows_to: rows.length },
      }, columns, rows);
    });
    spies = [startSpy, pollSpy];
    eventBus = new EventBus();
    const queryToolCtx = {
      preferences: { sqleditor: {} },
      params: { trans_id: 1, is_query_tool: true },
      mainContainerRef: { current: document.createElement('div') },
      modal: {},
    };
    render(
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
  };

  const select = (keys) => React.act(() => mockGridProps.onSelectedRowsChange(new Set(keys)));
  const addRow = () => fire(QUERY_TOOL_EVENTS.TRIGGER_ADD_ROWS, [[]], { isNewRow: true });
  // The ids shown in the grid, with null for a new row.
  const shownIds = () => mockGridProps.rows.map((r) => r.id ?? null);

  it('adds the row below the last selected row', async () => {
    await renderResult(makeRows(12));
    // Rows 3 and 11, whose keys are '2' and '10'.
    await select(['2', '10']);
    await addRow();
    expect(shownIds()).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, null, 12]);
  });

  it('adds the row below the row selected now', async () => {
    await renderResult(makeRows(5));
    await select(['1']);
    await select(['3']);
    await addRow();
    expect(shownIds()).toEqual([1, 2, 3, 4, null, 5]);
  });

  it('adds the row below the selected row after earlier rows were added', async () => {
    await renderResult(makeRows(5));
    await select(['3']);
    await addRow();
    await addRow();
    // Both new rows go straight below row 4.
    expect(shownIds()).toEqual([1, 2, 3, 4, null, null, 5]);
    await select(['4']);
    await addRow();
    expect(shownIds()).toEqual([1, 2, 3, 4, null, null, 5, null]);
  });
});
