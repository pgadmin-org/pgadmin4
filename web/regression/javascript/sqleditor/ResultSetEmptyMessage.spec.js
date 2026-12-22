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

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolDataGrid', () => ({
  __esModule: true,
  default: () => null,
}));

// The query start request never answers, so the query stays running.
const mockApi = {
  get: jest.fn(() => Promise.resolve({ data: {} })),
  delete: jest.fn().mockResolvedValue({}),
  post: jest.fn(() => new Promise(() => {})),
};
jest.mock('../../../pgadmin/static/js/api_instance', () => ({
  __esModule: true,
  default: () => mockApi,
  parseApiError: jest.fn(),
}));

import EventBus from 'sources/helpers/EventBus';
import Layout, { LayoutDocker, LayoutDockerContext, LAYOUT_EVENTS } from 'sources/helpers/Layout';
import { PgAdminProvider } from 'sources/PgAdminProvider';
import { ApplicationStateProvider } from '../../../pgadmin/settings/static/ApplicationStateProvider';
import { render, screen, act, fireEvent } from '@testing-library/react';
import Theme from 'sources/Theme';
import { QueryToolConnectionContext, QueryToolContext, QueryToolEventsContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { ResultSet, ResultSetUtils } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet';
import { PANELS, QUERY_TOOL_EVENTS } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolConstants';

describe('ResultSet Data Output', () => {
  const emptyText = 'No data output. Execute a query to get output.';
  const waitingText = 'Waiting for the query to complete...';
  let listeners, layout, view, eventBus, queryToolCtx, output;
  const pgAdmin = {Browser: {notifier: {errorText: jest.fn()}}};

  const fire = async (event, ...args) => {
    await act(async () => {
      (listeners[event] ?? []).forEach((fn) => fn(...args));
    });
  };

  beforeEach(() => {
    jest.clearAllMocks();
    listeners = {};
    layout = {eventBus: new EventBus(), openTab: jest.fn(), close: jest.fn(), isTabOpen: ()=>false};
    eventBus = {
      fireEvent: jest.fn(),
      registerListener: jest.fn((event, fn) => {
        (listeners[event] ??= []).push(fn);
        return () => {
          listeners[event] = listeners[event].filter((f) => f !== fn);
        };
      }),
      deregisterListener: jest.fn(),
    };
    queryToolCtx = {
      params: { trans_id: 1234, is_query_tool: true },
      preferences: { sqleditor: { download_results: { key: { key_code: 68 } } } },
      mainContainerRef: { current: document.createElement('div') },
    };
    output = connected => (
      <Theme>
        <QueryToolContext.Provider value={queryToolCtx}>
          <QueryToolEventsContext.Provider value={eventBus}>
            <LayoutDockerContext.Provider value={layout}>
              <PgAdminProvider value={pgAdmin}>
                <QueryToolConnectionContext.Provider value={{connected}}>
                  <ResultSet />
                </QueryToolConnectionContext.Provider>
              </PgAdminProvider>
            </LayoutDockerContext.Provider>
          </QueryToolEventsContext.Provider>
        </QueryToolContext.Provider>
      </Theme>
    );
    view = render(output(true));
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

  describe('pinned results', () => {
    beforeEach(async () => {
      jest.spyOn(ResultSetUtils.prototype, 'startExecution').mockResolvedValue(true);
      jest.spyOn(ResultSetUtils.prototype, 'pollForResult').mockImplementation(done=>{
        const pagination = {rows_from: 1, rows_to: 1, page_no: 1, page_count: 1, page_size: 1000};
        done({result_id: '123', rows_affected: 1, pagination}, [], []);
      });
      await fire(QUERY_TOOL_EVENTS.EXECUTION_START, 'SELECT 1', {});
      await fire(QUERY_TOOL_EVENTS.EXECUTION_END);
    });

    afterEach(() => {
      ResultSetUtils.prototype.startExecution.mockRestore();
      ResultSetUtils.prototype.pollForResult.mockRestore();
    });

    const pin = async () => {
      await act(async () => screen.getByRole('button', {name: 'Pin result'}).click());
    };

    it('keeps live shortcuts disabled on a split pin and when returning to the editor', async () => {
      mockApi.post.mockResolvedValueOnce({});
      await pin();
      const activate = id => act(async () => layout.eventBus.fireEvent(LAYOUT_EVENTS.ACTIVE, id));
      const download = () => act(async () => {
        queryToolCtx.mainContainerRef.current.dispatchEvent(new KeyboardEvent('keydown', {keyCode: 68, key: 'd'}));
      });
      const saved = () => eventBus.fireEvent.mock.calls.filter(
        ([event]) => event === QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS
      );
      await activate(PANELS.DATA_OUTPUT);
      await activate('pinned-123');
      await activate(PANELS.QUERY);
      await download();
      expect(saved()).toHaveLength(0);
      await activate(PANELS.DATA_OUTPUT);
      await download();
      expect(saved()).toHaveLength(1);
    });

    it('releases pins once on a transient connection change', async () => {
      mockApi.post.mockResolvedValueOnce({});
      await pin();
      view.rerender(output(false));
      view.rerender(output(true));
      expect(mockApi.delete).toHaveBeenCalledTimes(1);
      expect(layout.close).toHaveBeenCalledWith('pinned-123');
      expect(mockApi.delete).toHaveBeenCalledWith(mockApi.post.mock.calls[0][0]);
    });

    it('cleans up a lost response even if the DELETE also fails', async () => {
      mockApi.post.mockRejectedValueOnce(new Error('Network error'));
      mockApi.delete.mockRejectedValueOnce(new Error('Offline'));
      await pin();
      expect(layout.openTab).not.toHaveBeenCalled();
      expect(mockApi.delete).toHaveBeenCalledWith(mockApi.post.mock.calls[0][0]);
      expect(pgAdmin.Browser.notifier.errorText).toHaveBeenCalledTimes(1);
    });

    it('does not delete a result when the server refused the pin', async () => {
      mockApi.post.mockRejectedValueOnce({response: {status: 400}});
      await pin();
      expect(mockApi.delete).not.toHaveBeenCalled();
      expect(layout.openTab).not.toHaveBeenCalled();
    });
  });
});

// rc-dock reports programmatic focus as an update, not a tab click.
describe('ResultSet programmatic tab focus', () => {
  let docker, eventBus, container, totalRows, saveResults;

  const execute = async (count) => {
    const pagination = {
      rows_from: 1, rows_to: Math.min(count, 1000),
      page_no: 1, page_count: Math.ceil(count / 1000), page_size: 1000,
    };
    ResultSetUtils.prototype.pollForResult.mockImplementationOnce(done => {
      done({result_id: String(count), rows_affected: count, pagination}, [], []);
    });
    const sql = `SELECT generate_series(1, ${count})`;
    await act(async () => eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, sql, {}));
    await act(async () => eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END));
  };

  const pin = () => act(async () => screen.getByRole('button', {name: 'Pin result'}).click());
  const download = () => act(async () => {
    fireEvent.keyDown(container, {keyCode: 119, key: 'F8'});
  });

  beforeEach(async () => {
    mockApi.post.mockClear().mockResolvedValueOnce({});
    jest.spyOn(ResultSetUtils.prototype, 'startExecution').mockResolvedValue(true);
    jest.spyOn(ResultSetUtils.prototype, 'pollForResult');
    saveResults = jest.spyOn(ResultSetUtils.prototype, 'saveResultsToFile').mockResolvedValue();
    totalRows = jest.fn();
    eventBus = new EventBus();
    eventBus.registerListener(QUERY_TOOL_EVENTS.TOTAL_ROWS_COUNT, totalRows);
    container = document.createElement('div');
    const ctx = {
      params: {trans_id: 1234, is_query_tool: true},
      preferences: {sqleditor: {download_results: {key: {key_code: 119}}}},
      mainContainerRef: {current: container},
    };
    const defaultLayout = {dockbox: {mode: 'vertical', children: [
      {tabs: [LayoutDocker.getPanel({id: PANELS.QUERY, title: 'Query', content: <textarea aria-label="SQL editor" />})]},
      {tabs: [LayoutDocker.getPanel({id: PANELS.DATA_OUTPUT, title: 'Data Output', content: <ResultSet />})]},
    ]}};
    render(
      <Theme>
        <ApplicationStateProvider>
          <QueryToolContext.Provider value={ctx}>
            <QueryToolEventsContext.Provider value={eventBus}>
              <Layout defaultLayout={defaultLayout} getLayoutInstance={obj => { docker = obj; }} />
            </QueryToolEventsContext.Provider>
          </QueryToolContext.Provider>
        </ApplicationStateProvider>
      </Theme>
    );
    await execute(4500);
    await pin();
  });

  afterEach(() => {
    ResultSetUtils.prototype.startExecution.mockRestore();
    ResultSetUtils.prototype.pollForResult.mockRestore();
    saveResults.mockRestore();
  });

  it('restores the live row count and download shortcut on the next query', async () => {
    expect(docker.isTabVisible('pinned-4500')).toBe(true);
    screen.getByRole('textbox', {name: 'SQL editor'}).focus();
    await execute(1);
    expect(docker.isTabVisible(PANELS.DATA_OUTPUT)).toBe(true);
    expect(totalRows).toHaveBeenLastCalledWith(1);
    await download();
    expect(saveResults).toHaveBeenCalledTimes(1);
  });

  it('disables live shortcuts when pinning the same result again', async () => {
    expect(docker.isTabVisible('pinned-4500')).toBe(true);
    await act(async () => screen.getByText('Data Output').click());
    expect(docker.isTabVisible(PANELS.DATA_OUTPUT)).toBe(true);
    await download();
    expect(saveResults).toHaveBeenCalledTimes(1);
    await pin();
    expect(docker.isTabVisible('pinned-4500')).toBe(true);
    expect(mockApi.post).toHaveBeenCalledTimes(1);
    await download();
    expect(saveResults).toHaveBeenCalledTimes(1);
  });
});
