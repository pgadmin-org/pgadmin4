/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act, render } from '@testing-library/react';
import MockAdapter from 'axios-mock-adapter';
import axios from 'axios';
import pgAdmin from 'sources/pgadmin';
import { FileTreeX, TreeModelX } from '../../../pgadmin/static/js/components/PgTree';
import { Tree } from '../../../pgadmin/static/js/tree/tree';
import { ManageTreeNodes } from '../../../pgadmin/static/js/tree/tree_nodes';

jest.mock('react-virtualized-auto-sizer', () => ({
  AutoSizer: ({renderProp}) => renderProp({width: 400, height: 2000}),
}));

const node = (_type, _id, _pid, label, extra={}) => ({
  id: `${_type}_${_id}`, _type, _id, _pid, label, inode: true, icon: `icon-${_type}`, ...extra,
});

describe('Connection lost while loading tree nodes', () => {
  const Browser = pgAdmin.Browser;
  const DATABASES_URL = '/browser/database/nodes/1/1/';
  const ROLES_URL = '/browser/role/nodes/1/1/';
  const SERVER_URL = '/browser/server/children/1/1';
  const CONNECT_URL = '/browser/server/connect/1/1';
  const LOST = [503, {info: 'CONNECTION_LOST'}];
  let saved, savedServerMode, api, tree, connect, checkServer;

  // Runs the action and waits for the tree, which draws its rows on a timer.
  const settle = (action) => act(async () => {
    await action();
    await new Promise((resolve) => setTimeout(resolve, 20));
  });

  const find = (...labels) => labels.reduce(
    (item, label) => tree.children(item).find((c) => tree.itemData(c)._label === label), null);

  const server = () => find('Servers', 'PG');
  const databases = () => find('Servers', 'PG', 'Databases');
  const roles = () => find('Servers', 'PG', 'Roles');
  const disconnectEvents = () => Browser.Events.trigger.mock.calls.filter(
    ([name]) => name === 'pgadmin:server:disconnect');
  const serverIcon = () => tree.DOMFrom(server()).querySelector('.file-label i').className;

  // Loads the databases, which fails.
  const loadDatabases = async () => {
    await settle(() => tree.open(databases()));
    // The failed request is logged as well.
    console.error.mockClear();
  };
  const answer = (choice) => settle(() => {
    const [, , onYes, onClose] = Browser.notifier.confirm.mock.calls.at(-1);
    // The dialog calls both on Yes.
    if (choice === 'Yes') onYes();
    onClose();
  });

  beforeEach(async () => {
    saved = {...Browser};
    savedServerMode = pgAdmin.server_mode;
    const plain = {getNodeInfoLabel: () => null};
    // Connects the server when it is opened, as server.js does.
    connect = jest.fn((item, data) => {
      if (data.connected) return true;
      data.connected = true;
      checkServer = null;
      tree.setInode(item);
      setTimeout(() => tree.open(item), 0);
      return false;
    });
    Browser.URL = '/browser/';
    Browser.Events = {trigger: jest.fn()};
    Browser.notifier = {confirm: jest.fn(), error: jest.fn(), info: jest.fn()};
    Browser.Nodes = {
      server_group: plain, database: plain, 'coll-database': {...plain, is_collection: true},
      role: plain, 'coll-role': {...plain, is_collection: true},
      server: {...plain, callbacks: {beforeopen: connect}, generate_url: (_i, type) => `/browser/server/${type}/1/1`},
    };

    api = new MockAdapter(axios);
    api.onGet('/browser/server_group/children/1').reply(
      () => [200, {data: [node('server', 1, 1, 'PG', {connected: true})]}]);
    checkServer = null;
    api.onGet(SERVER_URL).reply(() => checkServer?.() ?? [200, {data: [
      node('coll-database', 1, 1, 'Databases'), node('coll-role', 1, 1, 'Roles')]}]);
    api.onGet(DATABASES_URL).reply(503, {info: 'CONNECTION_LOST'});

    const mtree = new ManageTreeNodes();
    mtree.init('/browser');
    const model = new TreeModelX({
      pathStyle: 'unix',
      getItems: async (path) => {
        if (path !== '/browser') return mtree.readNode(path);
        return [await mtree.addNode('/browser', '/browser/server_group_1', node('server_group', 1, null, 'Servers'))];
      },
      sortComparator: () => 0,
    }, '/browser');
    await model.root.ensureLoaded();
    await act(async () => {
      render(<FileTreeX model={model} height='100%' disableCache={true}
        onReady={(handle) => { tree = Browser.tree = new Tree(handle, mtree, Browser); }}
        create={async (parent, d) => mtree.addNode(parent, `${parent}/${d.id}`, d)}
        remove={mtree.removeNode} update={mtree.updateNode} />);
    });

    await settle(() => tree.open(find('Servers')));
    await settle(() => tree.open(server()));
    connect.mockClear();
    checkServer = () => LOST;
  });

  afterEach(() => {
    api.restore();
    Object.assign(Browser, saved);
    pgAdmin.server_mode = savedServerMode;
  });

  it('shows the server as disconnected', async () => {
    await loadDatabases();
    expect(Browser.notifier.confirm).toHaveBeenCalledTimes(1);
    expect(Browser.notifier.confirm.mock.calls[0][1]).not.toMatch(/Query Tool/i);
    expect(tree.itemData(server()).connected).toBe(false);
    expect(serverIcon()).toBe('icon-server-not-connected');
    // Stops the heartbeat.
    expect(disconnectEvents()).toEqual([
      ['pgadmin:server:disconnect', {item: server(), data: tree.itemData(server())}, false]]);
  });

  it.each([
    ['server mode', 'True', 'icon-shared-server-not-connected'],
    ['desktop mode', 'False', 'icon-server-not-connected'],
  ])('uses the right disconnected icon for a shared server in %s', async (_mode, serverMode, expectedIcon) => {
    pgAdmin.server_mode = serverMode;
    tree.itemData(server()).shared = true;
    await loadDatabases();
    expect(serverIcon()).toBe(expectedIcon);
  });

  it('offers to reconnect on a lost SSH tunnel', async () => {
    const sshLost = [503, {info: 'SSH_TUNNEL_CONNECTION_LOST'}];
    api.onGet(DATABASES_URL).reply(...sshLost);
    checkServer = () => sshLost;
    await loadDatabases();

    expect(Browser.notifier.confirm).toHaveBeenCalledTimes(1);
    expect(tree.itemData(server()).connected).toBe(false);
    await answer('Yes');
    expect(connect).toHaveBeenCalledTimes(1);
    expect(tree.itemData(server()).connected).toBe(true);
  });

  it('connects the server and loads its nodes again on Yes', async () => {
    await loadDatabases();
    api.onGet(DATABASES_URL).reply(() => [200, {data: [node('database', 5, 1, 'db')]}]);
    await settle(() => tree.select(databases()));
    await answer('Yes');

    expect(api.history.delete).toHaveLength(0);
    expect(connect).toHaveBeenCalled();
    expect(disconnectEvents()).toHaveLength(1);
    expect(tree.selected()).toBe(server());
    expect(tree.itemData(server()).connected).toBe(true);
    expect(tree.isOpen(server())).toBe(true);
    await settle(() => tree.open(databases()));
    expect(find('Servers', 'PG', 'Databases', 'db')).toBeDefined();
  });

  it('can be connected later on No', async () => {
    await loadDatabases();
    await answer('No');
    expect(connect).not.toHaveBeenCalled();
    expect(tree.isOpen(server())).toBe(false);

    api.onGet(DATABASES_URL).reply(() => [200, {data: [node('database', 5, 1, 'db')]}]);
    await settle(() => tree.open(server()));
    await settle(() => tree.open(databases()));
    expect(find('Servers', 'PG', 'Databases', 'db')).toBeDefined();
  });

  it.each([
    ['a lost database connection', (url) => url.reply(503, {info: 'CONNECTION_LOST'})],
    ['a timeout', (url) => url.timeout()],
  ])('only shows an error for %s if the server is connected', async (_name, fail) => {
    fail(api.onGet(DATABASES_URL));
    checkServer = null;
    await loadDatabases();

    expect(Browser.notifier.confirm).not.toHaveBeenCalled();
    expect(Browser.notifier.error).toHaveBeenCalledTimes(1);
    expect(tree.itemData(server()).connected).toBe(true);
    expect(tree.isOpen(server())).toBe(true);
    expect(disconnectEvents()).toHaveLength(0);
  });

  describe('when the server does not respond', () => {
    beforeEach(async () => {
      api.onGet(DATABASES_URL).timeout();
      checkServer = () => [504, {}];
      await loadDatabases();
    });

    it('warns that Query Tool connections will close and keeps the nodes on No', async () => {
      expect(Browser.notifier.confirm).toHaveBeenCalledTimes(1);
      expect(Browser.notifier.confirm.mock.calls[0][1]).toMatch(/Query Tool/i);
      await answer('No');
      expect(api.history.delete).toHaveLength(0);
      expect(tree.itemData(server()).connected).toBe(true);
      expect(databases()).toBeDefined();
      expect(disconnectEvents()).toHaveLength(0);
    });

    it('disconnects before connecting again on Yes', async () => {
      let finishDisconnect;
      const order = [];
      api.onDelete(CONNECT_URL).reply(() => new Promise((resolve) => {
        order.push('disconnect');
        finishDisconnect = resolve;
      }));
      const baseConnect = connect.getMockImplementation();
      connect.mockImplementation((item, data) => {
        order.push('connect');
        return baseConnect(item, data);
      });

      await answer('Yes');
      expect(order).toEqual(['disconnect']);
      expect(connect).not.toHaveBeenCalled();
      expect(disconnectEvents()).toHaveLength(0);
      expect(tree.itemData(server()).connected).toBe(true);

      await settle(() => finishDisconnect([200, {success: 1}]));
      expect(order).toEqual(['disconnect', 'connect']);
      expect(disconnectEvents()).toHaveLength(1);
      expect(disconnectEvents()[0][1].data).toBe(tree.itemData(server()));
      expect(connect).toHaveBeenCalledTimes(1);
      expect(connect.mock.results[0].value).toBe(false);
      expect(tree.itemData(server()).connected).toBe(true);
      expect(tree.isOpen(server())).toBe(true);
    });

    it('stops the heartbeat if a refresh marks the server disconnected before Yes', async () => {
      await settle(() => tree.update(server(), {...tree.itemData(server()), connected: false}));
      await answer('Yes');

      expect(api.history.delete).toHaveLength(0);
      expect(disconnectEvents()).toHaveLength(1);
      expect(connect).toHaveBeenCalledTimes(1);
      expect(tree.itemData(server()).connected).toBe(true);
    });

    it('stops the heartbeat if a refresh marks the server disconnected during disconnect', async () => {
      let finishDisconnect;
      api.onDelete(CONNECT_URL).reply(() => new Promise((resolve) => {
        finishDisconnect = resolve;
      }));

      await answer('Yes');
      // A refresh does not send the disconnect event.
      await settle(() => tree.update(server(), {...tree.itemData(server()), connected: false}));
      await settle(() => finishDisconnect([200, {success: 1}]));

      expect(disconnectEvents()).toHaveLength(1);
      expect(connect).toHaveBeenCalledTimes(1);
      expect(tree.itemData(server()).connected).toBe(true);
    });

    it('stops the heartbeat if the server node is replaced during disconnect', async () => {
      let finishDisconnect;
      api.onDelete(CONNECT_URL).reply(() => new Promise((resolve) => {
        finishDisconnect = resolve;
      }));

      const oldServer = server();
      await answer('Yes');
      await settle(() => tree.refresh(find('Servers')));
      expect(server()).not.toBe(oldServer);
      await settle(() => finishDisconnect([200, {success: 1}]));

      expect(disconnectEvents()).toHaveLength(1);
      expect(disconnectEvents()[0][1].item).toBe(oldServer);
      expect(connect).not.toHaveBeenCalled();
    });

    it.each([
      ['an HTTP error', (url) => url.reply(
        401, {success: 0, errormsg: 'Server could not be disconnected.'},
        {'content-type': 'application/json'}), /could not be disconnected/i],
      ['an unsuccessful response', (url) => url.reply(
        200, {success: 0, errormsg: 'Server could not be disconnected.'}), /could not be disconnected/i],
      ['a timeout', (url) => url.timeout(), /timeout/i],
    ])('does not connect and reports the error if disconnect fails with %s', async (_name, fail, expectedError) => {
      fail(api.onDelete(CONNECT_URL));
      await answer('Yes');

      expect(api.history.delete).toHaveLength(1);
      expect(Browser.notifier.error).toHaveBeenCalledTimes(1);
      expect(Browser.notifier.error).toHaveBeenCalledWith(expect.stringMatching(expectedError));
      expect(connect).not.toHaveBeenCalled();
      expect(disconnectEvents()).toHaveLength(0);
      expect(tree.itemData(server()).connected).toBe(true);
      expect(databases()).toBeDefined();

      // Reconnect prompt can still be triggered again afterwards.
      await settle(() => tree.refresh(databases()));
      console.error.mockClear();
      expect(Browser.notifier.confirm).toHaveBeenCalledTimes(2);
    });

    it('clears pending state and updates current metadata if the server refreshes during disconnect', async () => {
      let finishDisconnect;
      api.onDelete(CONNECT_URL).reply(() => new Promise((resolve) => {
        finishDisconnect = resolve;
      }));

      await answer('Yes');
      // Mimic onRefreshTreeNode replacing the server metadata object in place.
      await settle(() => tree.update(server(), {...tree.itemData(server())}));

      await settle(() => finishDisconnect([500, {}]));
      expect(Browser.notifier.error).toHaveBeenCalledTimes(1);
      expect(connect).not.toHaveBeenCalled();

      // Reconnect prompt must still open after the refresh + failed disconnect,
      // and succeeding after another refresh must disconnect the current metadata.
      await settle(() => tree.refresh(databases()));
      console.error.mockClear();
      expect(Browser.notifier.confirm).toHaveBeenCalledTimes(2);

      api.onDelete(CONNECT_URL).reply(() => new Promise((resolve) => {
        finishDisconnect = resolve;
      }));
      await answer('Yes');
      await settle(() => tree.update(server(), {...tree.itemData(server())}));
      await settle(() => finishDisconnect([200, {success: 1}]));

      expect(disconnectEvents()).toHaveLength(1);
      expect(disconnectEvents()[0][1].data).toBe(tree.itemData(server()));
      expect(connect).toHaveBeenCalledTimes(1);
      expect(connect.mock.results[0].value).toBe(false);
      expect(tree.itemData(server()).connected).toBe(true);
    });
  });

  it('asks once when two nodes fail at the same time', async () => {
    const checks = [];
    api.onGet(ROLES_URL).reply(503, {info: 'CONNECTION_LOST'});
    checkServer = () => new Promise((resolve) => {
      checks.push(() => resolve([500, {}]));
    });
    // They finish loading once the server has been checked.
    const loads = [];
    await settle(() => { loads.push(tree.open(databases()), tree.open(roles())); });
    console.error.mockClear();

    await settle(() => checks[0]());
    await answer('No');
    await settle(() => checks.slice(1).forEach((finish) => finish()));
    await settle(() => Promise.all(loads));
    expect(Browser.notifier.confirm).toHaveBeenCalledTimes(1);

    // It asks again if a node fails later.
    let reload;
    await settle(() => { reload = tree.refresh(databases()); });
    console.error.mockClear();
    await settle(() => checks[checks.length - 1]());
    await settle(() => reload);
    expect(Browser.notifier.confirm).toHaveBeenCalledTimes(2);
  });

  describe('when another node was loading and the server is connected again', () => {
    let finish, staleLoad;
    beforeEach(async () => {
      api.onGet(ROLES_URL).replyOnce(() => new Promise((resolve) => { finish = resolve; }));
      // Its item is removed from the tree before it is loaded.
      await settle(() => { staleLoad = tree.open(roles()).catch(() => {/* not in the tree */}); });
      await loadDatabases();
      await answer('Yes');
      api.onGet(ROLES_URL).reply(() => [200, {data: [node('role', 7, 1, 'new')]}]);
    });

    it('ignores its failure', async () => {
      await settle(() => finish([503, {info: 'CONNECTION_LOST'}]));
      await settle(() => staleLoad);
      console.error.mockClear();
      expect(Browser.notifier.confirm).toHaveBeenCalledTimes(1);
      expect(tree.itemData(server()).connected).toBe(true);
      expect(tree.isOpen(server())).toBe(true);
    });

    it('ignores its nodes', async () => {
      await settle(() => finish([200, {data: [node('role', 7, 1, 'old')]}]));
      await settle(() => staleLoad);
      await settle(() => tree.open(roles()));
      expect(tree.children(roles()).map((c) => tree.itemData(c)._label)).toEqual(['new']);
    });
  });
});
