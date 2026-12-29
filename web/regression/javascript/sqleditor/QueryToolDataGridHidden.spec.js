/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The text and JSON editors render into the document body, so hiding the grid,
// as the Single Record View does, must close them. Otherwise they stay on
// screen and can still change the row.

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', () => {
  const React = require('react');
  return {
    QueryToolContext: React.createContext(null),
    QueryToolConnectionContext: React.createContext(null),
    QueryToolEventsContext: React.createContext(null),
  };
});

jest.mock('../../../pgadmin/static/js/components/JsonEditor', () => ({
  __esModule: true,
  default: () => null,
}));

// Stands in for the grid, showing the open editor of the column mockOpenKey.
let mockOpenKey;
jest.mock('../../../pgadmin/static/js/components/PgReactDataGrid', () => ({
  __esModule: true,
  default: ({ columns, rows, onRowsChange }) => {
    const { useState } = require('react');
    const [open, setOpen] = useState(true);
    const column = columns.find((c) => c.key == mockOpenKey);
    return open && column ? column.renderEditCell({
      column, row: rows[0], onRowChange: onRowsChange, onClose: () => setOpen(false),
    }) : null;
  },
}));

import { render, fireEvent } from '@testing-library/react';
import Theme from 'sources/Theme';
import EventBus from '../../../pgadmin/static/js/helpers/EventBus';
import { PgAdminProvider } from '../../../pgadmin/static/js/PgAdminProvider';
import { QueryToolEventsContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import QueryToolDataGrid, { RowInfoContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolDataGrid';

const rows = [{ pk: '1', val: 'abc', doc: '{"a": 1}' }];
const column = { display_type: 'text', can_edit: true };
const columns = [
  { ...column, key: 'val', name: 'val', display_name: 'val', cell: 'string' },
  { ...column, key: 'doc', name: 'doc', display_name: 'doc', cell: 'Json' },
];

describe('QueryToolDataGrid hidden', () => {
  let canvasSpy;

  beforeEach(() => {
    // Used for the column widths, but not available in jsdom.
    canvasSpy = jest.spyOn(HTMLCanvasElement.prototype, 'getContext')
      .mockReturnValue({ measureText: () => ({ width: 50 }) });
  });

  afterEach(() => {
    canvasSpy.mockRestore();
  });

  it.each(['val', 'doc'])('closes the editor of the column %s without saving', (key) => {
    mockOpenKey = key;
    const onRowsChange = jest.fn();
    const eventBus = new EventBus();
    const selection = new Set();
    const noop = () => {/* Not needed here */};
    const getKey = (row) => row.pk;
    const grid = (hidden) => (
      <Theme>
        <PgAdminProvider value={{ Browser: { notifier: {} } }}>
          <QueryToolEventsContext.Provider value={eventBus}>
            <RowInfoContext.Provider value={{ getCellElement: () => null }}>
              <QueryToolDataGrid columns={columns} rows={rows} rowKeyGetter={getKey} hidden={hidden}
                onRowsChange={onRowsChange} selectedRows={selection} onSelectedRowsChange={noop}
                selectedColumns={selection} onSelectedColumnsChange={noop} onSelectedCellChange={noop} />
            </RowInfoContext.Provider>
          </QueryToolEventsContext.Provider>
        </PgAdminProvider>
      </Theme>
    );
    const { rerender } = render(grid(false));
    const editor = () => document.querySelector('[data-label="pg-editor"]');
    expect(editor()).toBeInTheDocument();
    const input = editor().querySelector('textarea');
    input && fireEvent.change(input, { target: { value: 'changed' } });

    rerender(grid(true));
    expect(editor()).toBeNull();
    // Closed for good, not only while the grid is hidden.
    rerender(grid(false));
    expect(editor()).toBeNull();
    expect(onRowsChange).not.toHaveBeenCalled();
  });
});
