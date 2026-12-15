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
import { recordRecentServer } from '../../../pgadmin/dashboard/static/js/recent_servers';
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
    utils: {app_version_int: '92000', help_available: true},
    tree: {
      findNodeWithToggle: jest.fn(() => Promise.resolve('server-item')),
      select: jest.fn(),
    },
    Events: {
      on: jest.fn((name, fn) => { listeners[name] = fn; }),
      off: jest.fn((name) => { delete listeners[name]; }),
    },
  };

  const mockServers = (serverList) => {
    const get = jest.fn(() => Promise.resolve(
      {data: {data: {status: true, result: {server_list: serverList}}}}));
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
    localStorage.clear();
    pgBrowser.utils.help_available = true;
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

  it('stays neutral when the server list could not be fetched', async () => {
    const get = jest.fn(() => Promise.resolve(
      {data: {data: {status: false, result: {server_list: []}}}}));
    getApiInstance.mockReturnValue({get});
    await renderDashboard();

    expect(screen.queryByText(/Get started by adding a server/)).toBeNull();
    expect(screen.queryByText(/Select a server in the Object Explorer/)).toBeNull();
    expect(screen.getByRole('button', {name: 'Add New Server'}).className)
      .toContain('WelcomeDashboard-secondary');
  });

  it('checks again when a server group is removed from the tree', async () => {
    mockServers({'Servers': [{label: 'Test server', value: 1}]});
    await renderDashboard();

    const recheck = mockServers({'Servers': []});
    act(() => {
      listeners['pgadmin-browser:tree:removed'](null, {_type: 'server_group'});
    });
    expect(await screen.findByText(/Get started by adding a server/)).toBeInTheDocument();
    expect(recheck).toHaveBeenCalledTimes(1);
  });

  it('ignores a response overtaken by a newer request', async () => {
    let resolveFirst;
    const first = jest.fn(() => new Promise((resolve) => { resolveFirst = resolve; }));
    getApiInstance.mockReturnValue({get: first});
    await renderDashboard();

    mockServers({'Servers': [{label: 'Test server', value: 1}]});
    act(() => {
      listeners['pgadmin-browser:tree:added'](null, {_type: 'server'});
    });
    expect(await screen.findByText(/Select a server in the Object Explorer/)).toBeInTheDocument();

    await act(async () => {
      resolveFirst({data: {data: {status: true, result: {server_list: {'Servers': []}}}}});
    });
    expect(screen.getByText(/Select a server in the Object Explorer/)).toBeInTheDocument();
  });

  it('hides server buttons the user has no permission for', async () => {
    current_user.permissions = [];
    mockServers({'Servers': []});
    await renderDashboard();

    expect(screen.queryByRole('button', {name: 'Add New Server'})).toBeNull();
    expect(screen.queryByRole('button', {name: 'Import Servers...'})).toBeNull();
    expect(screen.getByRole('button', {name: 'Preferences'})).toBeInTheDocument();
  });

  it('shows the version with a link to its release notes', async () => {
    mockServers({});
    await renderDashboard();

    expect(screen.getByText(/Version 9\.20/)).toBeInTheDocument();
    expect(screen.getByRole('link', {name: 'What\'s new'}).getAttribute('href'))
      .toBe('/help.static/release_notes_9_20.html');
  });

  it('links to the online documentation when the local copy is not built', async () => {
    pgBrowser.utils.help_available = false;
    mockServers({});
    await renderDashboard();

    expect(screen.getByRole('link', {name: 'What\'s new'}).getAttribute('href'))
      .toBe('https://www.pgadmin.org/docs/pgadmin4/latest/release_notes_9_20.html');
  });

  it('lists recently used servers that still exist and selects one on click', async () => {
    recordRecentServer(7);
    recordRecentServer(99);
    recordRecentServer(3);
    mockServers({
      'Servers': [{label: 'Test server', value: 3, sgid: 1}],
      'Other': [{label: 'Second test server', value: 7, sgid: 2}],
    });
    await renderDashboard();

    const recent = screen.getAllByRole('button')
      .filter((b) => b.className.includes('WelcomeDashboard-recentServer'))
      .map((b) => b.textContent);
    expect(recent).toEqual(['Test server', 'Second test server']);

    await act(async () => {
      screen.getByRole('button', {name: 'Second test server'}).click();
    });
    expect(pgBrowser.tree.findNodeWithToggle)
      .toHaveBeenCalledWith(['server_group_2', 'server_7']);
    expect(pgBrowser.tree.select).toHaveBeenCalledWith('server-item', true, 'center');
  });

  it('shows no recent servers when none have been used', async () => {
    mockServers({'Servers': [{label: 'Test server', value: 3, sgid: 1}]});
    await renderDashboard();

    expect(screen.queryByText('Recent')).toBeNull();
  });
});
