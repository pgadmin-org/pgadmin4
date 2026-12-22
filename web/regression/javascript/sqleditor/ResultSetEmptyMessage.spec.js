/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The Loader's backdrop is translucent by design, so the Data Output panel
// must not render its 'No data output' message underneath the 'Waiting for
// the query to complete...' loader, or the two texts overlap. #11117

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

// The query start request never answers, so the query stays running.
const mockApi = {
  get: jest.fn(() => Promise.resolve({ data: {} })),
  post: jest.fn(() => new Promise(() => {})),
};
jest.mock('../../../pgadmin/static/js/api_instance', () => ({
  __esModule: true,
  default: () => mockApi,
  parseApiError: jest.fn(),
}));

import { render, screen, act } from '@testing-library/react';
import Theme from 'sources/Theme';
import { QueryToolContext, QueryToolEventsContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { ResultSet } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet';
import { QUERY_TOOL_EVENTS } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolConstants';

describe('ResultSet empty Data Output message', () => {
  const emptyText = 'No data output. Execute a query to get output.';
  const waitingText = 'Waiting for the query to complete...';
  let listeners;

  const fire = async (event, ...args) => {
    await act(async () => {
      (listeners[event] ?? []).forEach((fn) => fn(...args));
    });
  };

  beforeEach(() => {
    listeners = {};
    const eventBus = {
      fireEvent: jest.fn(),
      registerListener: jest.fn((event, fn) => {
        (listeners[event] ??= []).push(fn);
        return () => {
          listeners[event] = listeners[event].filter((f) => f !== fn);
        };
      }),
      deregisterListener: jest.fn(),
    };
    const queryToolCtx = {
      params: { trans_id: 1234, is_query_tool: true },
      preferences: { sqleditor: {} },
      mainContainerRef: { current: document.createElement('div') },
    };
    render(
      <Theme>
        <QueryToolContext.Provider value={queryToolCtx}>
          <QueryToolEventsContext.Provider value={eventBus}>
            <ResultSet />
          </QueryToolEventsContext.Provider>
        </QueryToolContext.Provider>
      </Theme>
    );
  });

  it('shows the empty message before any query runs', () => {
    expect(screen.getByText(emptyText)).toBeInTheDocument();
    expect(screen.queryByText(waitingText)).not.toBeInTheDocument();
  });

  it('hides the empty message whilst the query runs and restores it after', async () => {
    await fire(QUERY_TOOL_EVENTS.EXECUTION_START, 'SELECT 1', {});

    expect(screen.getByText(waitingText)).toBeInTheDocument();
    expect(screen.queryByText(emptyText)).not.toBeInTheDocument();

    await fire(QUERY_TOOL_EVENTS.EXECUTION_END);

    expect(screen.queryByText(waitingText)).not.toBeInTheDocument();
    expect(screen.getByText(emptyText)).toBeInTheDocument();
  });
});
