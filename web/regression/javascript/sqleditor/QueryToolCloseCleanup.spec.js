/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// Closing a Query Tool tab or window discards its page without unmounting its
// React components. Anything it registered on the main window has to be removed
// on 'pagehide', or the main window keeps the closed tool, with all of its
// rows, in memory until pgAdmin runs out of it. #11187

jest.mock('sources/url_for', () => ({
  __esModule: true,
  default: jest.fn((endpoint) => `/mock/${endpoint}`),
}));
jest.mock('../../../pgadmin/static/js/api_instance');

// Only the component's own listeners are under test, so leave out the panels,
// some of which have ESM-only dependencies that Jest cannot load.
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/Query', () => ({__esModule: true, default: () => null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/ConnectionBar', () => ({ConnectionBar: () => null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet', () => ({ResultSet: () => null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/StatusBar', () => ({StatusBar: () => null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/MainToolBar', () => ({MainToolBar: () => null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/QueryHistory', () => ({QueryHistory: () => null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/NLQChatPanel', () => ({NLQChatPanel: () => null}));

import { render, act } from '@testing-library/react';
import pgAdmin from '../fake_pgadmin';
import { withTheme } from '../fake_theme';
import EventBus from '../../../pgadmin/static/js/helpers/EventBus';
import ModalProvider from '../../../pgadmin/static/js/helpers/ModalProvider';
import getApiInstance, { callFetch } from '../../../pgadmin/static/js/api_instance';
import { ApplicationStateProvider } from '../../../pgadmin/settings/static/ApplicationStateProvider';
import QueryToolComponent from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { LAYOUT_EVENTS } from '../../../pgadmin/static/js/helpers/Layout';
import usePreferences from '../../../pgadmin/preferences/static/js/store';

describe('Query Tool listeners on the main window', () => {
  const ThemedQueryTool = withTheme(QueryToolComponent);
  let mainDocker, mainEvents, originalPgAdmin;

  const renderQueryTool = async () => {
    let ctrl;
    await act(async () => {
      ctrl = render(
        <ApplicationStateProvider>
          <ModalProvider>
            <ThemedQueryTool
              params={{
                trans_id: 1, sgid: 1, sid: 1, did: 1, is_query_tool: true, title: 'qt',
                user: 'postgres', role: '', server_name: 'server', database_name: 'db',
              }}
              pgWindow={window} pgAdmin={pgAdmin}
              qtPanelDocker={mainDocker} qtPanelId="id-query-tool_1"
            />
          </ModalProvider>
        </ApplicationStateProvider>
      );
    });
    return ctrl;
  };

  beforeEach(() => {
    originalPgAdmin = window.pgAdmin;
    pgAdmin.qt_default_placeholder = '%DATABASE%/%USERNAME%@%SERVER%';
    mainEvents = new EventBus();
    window.pgAdmin = {...pgAdmin, Browser: {...pgAdmin.Browser, Events: mainEvents}};
    mainDocker = {eventBus: new EventBus(), find: jest.fn(), isTabVisible: () => true};
    getApiInstance.mockReturnValue({
      get: jest.fn().mockResolvedValue({data: {}}),
      post: jest.fn().mockResolvedValue({data: {}}),
    });
    callFetch.mockResolvedValue({});
  });

  afterEach(() => {
    window.pgAdmin = originalPgAdmin;
  });

  it('are removed when the tab or window is closed', async () => {
    await renderQueryTool();
    expect(mainDocker.eventBus._eventListeners).toHaveLength(3);
    expect(mainEvents._eventListeners.length).toBeGreaterThan(0);

    window.dispatchEvent(new Event('pagehide'));

    expect(mainDocker.eventBus._eventListeners).toHaveLength(0);
    expect(mainEvents._eventListeners).toHaveLength(0);
    // The database connection must still be released on close.
    expect(callFetch).toHaveBeenCalledWith('/mock/sqleditor.close', expect.objectContaining({method: 'DELETE'}));
  });

  it('are removed when the component is unmounted', async () => {
    const ctrl = await renderQueryTool();
    ctrl.unmount();
    expect(mainDocker.eventBus._eventListeners).toHaveLength(0);
    expect(mainEvents._eventListeners).toHaveLength(0);
  });

  describe('and the connection status requests', () => {
    let hidden;

    beforeEach(() => {
      jest.useFakeTimers();
      hidden = jest.spyOn(document, 'hidden', 'get').mockReturnValue(false);
      usePreferences.setState({version: 1, data: [
        {module: 'sqleditor', name: 'connection_status', value: true},
        {module: 'sqleditor', name: 'connection_status_fetch_time', value: 2},
      ]});
    });

    afterEach(() => {
      hidden.mockRestore();
      jest.useRealTimers();
    });

    const statusRequests = async ({fromStart=false}={}) => {
      const { get } = getApiInstance();
      !fromStart && get.mockClear();
      await act(async () => jest.advanceTimersByTimeAsync(10000));
      return get.mock.calls.filter(([url]) => url == '/mock/sqleditor.connection_status').length;
    };
    const layoutChanged = async (visible, event=LAYOUT_EVENTS.CHANGE) => {
      mainDocker.isTabVisible = () => visible;
      mainDocker.eventBus.fireEvent(event, 'id-query-tool_2');
      await act(async () => jest.advanceTimersByTimeAsync(200));
    };
    const showWindow = async (visible) => {
      hidden.mockReturnValue(!visible);
      await act(async () => document.dispatchEvent(new Event('visibilitychange')));
    };

    it('stop while another tab is in front', async () => {
      await renderQueryTool();
      expect(await statusRequests()).toBeGreaterThan(0);
      await layoutChanged(false);
      expect(await statusRequests()).toBe(0);
      await layoutChanged(true);
      expect(await statusRequests()).toBeGreaterThan(0);
      // Also if the other tab was opened while the window was hidden.
      await showWindow(false);
      await layoutChanged(false);
      await showWindow(true);
      expect(await statusRequests()).toBe(0);
    });

    it('go on if the tab that is selected is next to this one, not in front of it', async () => {
      await renderQueryTool();
      await layoutChanged(true, LAYOUT_EVENTS.ACTIVE);
      expect(await statusRequests()).toBeGreaterThan(0);
      await layoutChanged(false, LAYOUT_EVENTS.ACTIVE);
      expect(await statusRequests()).toBe(0);
    });

    it('do not start in a tab that is behind another one from the start', async () => {
      mainDocker.isTabVisible = () => false;
      await renderQueryTool();
      expect(await statusRequests({fromStart: true})).toBe(0);
    });

    it('stop in a browser tab of its own only while that is hidden', async () => {
      // The main window has no tab for this tool, and it is loaded in the background.
      hidden.mockReturnValue(true);
      await renderQueryTool();
      await layoutChanged(true);
      expect(await statusRequests({fromStart: true})).toBe(0);
      await showWindow(true);
      expect(await statusRequests()).toBeGreaterThan(0);
    });
  });
});
