/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { render, screen, act } from '@testing-library/react';
import getApiInstance from '../../../pgadmin/static/js/api_instance';
import current_user from 'pgadmin.user_management.current_user';
import WelcomeDashboard from '../../../pgadmin/dashboard/static/js/WelcomeDashboard';
import { withTheme } from '../fake_theme';

jest.mock('../../../pgadmin/static/js/api_instance', () => ({
  __esModule: true, default: jest.fn(),
}));

jest.mock('sources/url_for', () => ({
  __esModule: true,
  default: jest.fn((endpoint, args) => `/${endpoint}/${args?.filename ?? ''}`),
}));

describe('WelcomeDashboard', () => {
  const ThemedDashboard = withTheme(WelcomeDashboard);
  const listeners = {};
  const pgBrowser = {
    utils: {app_version_int: '92000'},
    Events: {
      on: jest.fn((name, fn) => { listeners[name] = fn; }),
      off: jest.fn((name) => { delete listeners[name]; }),
    },
  };

  const mockServers = (serverList) => {
    const get = jest.fn(() => Promise.resolve(
      {data: {data: {result: {server_list: serverList}}}}));
    getApiInstance.mockReturnValue({get});
    return get;
  };

  const renderDashboard = async () => {
    let view;
    await act(async () => {
      view = render(<ThemedDashboard pgBrowser={pgBrowser} />);
    });
    return view;
  };

  beforeEach(() => {
    current_user.permissions = ['object_register_server', 'tools_import_export_servers'];
  });

  afterEach(() => {
    delete current_user.permissions;
  });

  it('suggests adding or importing a server when none are registered', async () => {
    mockServers({'Servers': []});
    await renderDashboard();

    expect(screen.getByText(/Get started by adding a server/)).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Add New Server'}).className)
      .toContain('WelcomeDashboard-primary');
    expect(screen.getByRole('button', {name: 'Import Servers...'})).toBeInTheDocument();
  });

  it('points at the Object Explorer once servers exist', async () => {
    mockServers({'Servers': [{label: 'Test server', value: 1}]});
    await renderDashboard();

    expect(screen.getByText(/Select a server in the Object Explorer/)).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Add New Server'}).className)
      .toContain('WelcomeDashboard-secondary');
  });

  it('checks again when a server is added to the tree', async () => {
    const get = mockServers({'Servers': []});
    await renderDashboard();
    expect(get).toHaveBeenCalledTimes(1);

    const recheck = mockServers({'Servers': [{label: 'Test server', value: 1}]});
    act(() => {
      listeners['pgadmin-browser:tree:added'](null, {_type: 'database'});
      listeners['pgadmin-browser:tree:added'](null, {_type: 'server'});
      listeners['pgadmin-browser:tree:added'](null, {_type: 'server'});
    });
    expect(await screen.findByText(/Select a server in the Object Explorer/)).toBeInTheDocument();
    expect(recheck).toHaveBeenCalledTimes(1);
  });

  it('hides server buttons the user has no permission for', async () => {
    current_user.permissions = [];
    mockServers({'Servers': []});
    await renderDashboard();

    expect(screen.queryByRole('button', {name: 'Add New Server'})).toBeNull();
    expect(screen.queryByRole('button', {name: 'Import Servers...'})).toBeNull();
    expect(screen.getByRole('button', {name: 'Configure pgAdmin'})).toBeInTheDocument();
  });

  it('shows the version with a link to its release notes', async () => {
    mockServers({});
    await renderDashboard();

    expect(screen.getByText(/Version 9\.20/)).toBeInTheDocument();
    expect(screen.getByRole('link', {name: 'What\'s new'}).getAttribute('href'))
      .toBe('/help.static/release_notes_9_20.html');
  });
});
