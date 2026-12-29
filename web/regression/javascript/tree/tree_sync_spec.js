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
import { FileType } from 'react-aspen';
import pgAdmin from 'sources/pgadmin';
import usePreferences from '../../../pgadmin/preferences/static/js/store';
import { FileTreeX, TreeModelX } from '../../../pgadmin/static/js/components/PgTree';
import { Tree } from '../../../pgadmin/static/js/tree/tree';
import { ManageTreeNodes } from '../../../pgadmin/static/js/tree/tree_nodes';
import { TreeSync } from '../../../pgadmin/static/js/tree/tree_sync';

jest.mock('react-virtualized-auto-sizer', () => ({
  AutoSizer: ({renderProp}) => renderProp({width: 400, height: 2000}),
}));

const compare = (a, b) => (a < b ? -1 : (a > b ? 1 : 0));

const node = (_type, _id, _pid, label, inode=true) => ({
  id: `${_type}_${_id}`, _type, _id, _pid, label, inode, icon: `icon-${_type}`,
});
const table = (id, label) => node('table', id, 2200, label);
const column = (id, label, type) => ({
  ...node('column', id, 16001, label, false), displaytypname: type,
});

describe('TreeSync', () => {
  const Browser = pgAdmin.Browser;
  const saved = {};
  let api, urls, tree, sync, tables, views, columns, databases, roles, resourceGroups, serverChildren, collections;

  // Labels of the rows shown, indented by their depth below the server.
  const rows = () => {
    const model = tree.tree.getModel();
    const res = [];
    for (let i = 0; i < model.root.branchSize; i++) {
      const item = model.root.getFileEntryAtIndex(i);
      res.push(' '.repeat(item.depth - 1) + tree.itemData(item)._label);
    }
    return res;
  };

  const find = (...labels) => labels.reduce(
    (item, label) => tree.children(item).find((c) => tree.itemData(c)._label === label), null);

  // Runs the action and waits for the tree, which draws its rows on a timer.
  const settle = (action) => act(async () => {
    await action();
    await new Promise((resolve) => setTimeout(resolve, 20));
  });

  const open = async (...labels) => {
    for (let i = 1; i <= labels.length; i++) {
      await settle(() => tree.open(find(...labels.slice(0, i))));
    }
    return find(...labels);
  };

  const run = async (commands=['CREATE TABLE'], did=5) => {
    urls.length = 0;
    await settle(() => sync.sync(1, did, commands));
  };

  const TABLES = ['Servers', 'PG', 'Databases', 'db', 'Schemas', 'public', 'Tables'];

  beforeEach(async () => {
    Object.assign(saved, {
      Nodes: Browser.Nodes, URL: Browser.URL, tree: Browser.tree,
      menus: Browser.enable_disable_menus, Events: Browser.Events, notifier: Browser.notifier,
    });
    const plain = {getNodeInfoLabel: () => null};
    Browser.URL = '/browser/';
    Browser.Events = {trigger: jest.fn()};
    Browser.notifier = {errorText: jest.fn()};
    Browser.enable_disable_menus = jest.fn();
    Browser.Nodes = {
      server_group: plain,
      server: {...plain, parent_type: 'server_group'},
      database: {...plain, parent_type: 'server'},
      role: {...plain, parent_type: 'server'},
      resource_group: {...plain, parent_type: 'server'},
      schema: {...plain, parent_type: 'database'},
      table: {...plain, parent_type: 'schema'},
      view: {...plain, parent_type: 'schema'},
      column: {parent_type: ['table', 'view'], getNodeInfoLabel: (d) => d.displaytypname},
      ..._collections(['database', 'role', 'resource_group', 'schema', 'table', 'view', 'column']),
    };

    tables = [table(16001, 'alpha'), table(16002, 'gamma')];
    views = [];
    columns = [column(1, 'id', 'integer'), column(2, 'name', 'text')];
    databases = [node('database', 5, 1, 'db'), node('database', 6, 1, 'other')];
    roles = [node('role', 10, 1, 'postgres', false)];
    resourceGroups = [node('resource_group', 20, 1, 'default_group', false)];

    urls = [];
    api = new MockAdapter(axios);
    const reply = (url, getNodes) => api.onGet(url).reply(() => {
      urls.push(url);
      return [200, {data: _copy(getNodes())}];
    });
    serverChildren = [
      node('coll-database', 1, 1, 'Databases'),
      node('coll-role', 1, 1, 'Login/Group Roles'),
      node('coll-resource_group', 1, 1, 'Resource Groups'),
    ];
    reply('/browser/server_group/children/1', () => [{...node('server', 1, 1, 'PG'), connected: true}]);
    reply('/browser/server/children/1/1', () => serverChildren);
    reply('/browser/database/nodes/1/1/', () => databases);
    reply('/browser/role/nodes/1/1/', () => roles);
    reply('/browser/resource_group/nodes/1/1/', () => resourceGroups);
    reply('/browser/database/children/1/1/5', () => [node('coll-schema', 5, 5, 'Schemas')]);
    reply('/browser/schema/nodes/1/1/5/', () => [node('schema', 2200, 5, 'public')]);
    collections = [node('coll-table', 2200, 2200, 'Tables'), node('coll-view', 2200, 2200, 'Views')];
    reply('/browser/schema/children/1/1/5/2200', () => collections);
    reply('/browser/table/nodes/1/1/5/2200/', () => tables);
    reply('/browser/view/nodes/1/1/5/2200/', () => views);
    reply('/browser/table/children/1/1/5/2200/16001', () => [node('coll-column', 16001, 16001, 'Columns')]);
    reply('/browser/column/nodes/1/1/5/2200/16001/', () => columns);

    const mtree = new ManageTreeNodes();
    mtree.init('/browser');
    const model = new TreeModelX({
      pathStyle: 'unix',
      getItems: async (path) => {
        if (path !== '/browser') return mtree.readNode(path);
        return [await mtree.addNode('/browser', '/browser/server_group_1', node('server_group', 1, null, 'Servers'))];
      },
      sortComparator: (a, b) => (
        a._metadata?.data._type == 'column' ? 0 : compare(a.fileName, b.fileName)),
    }, '/browser');
    await model.root.ensureLoaded();

    await act(async () => {
      render(<FileTreeX model={model} height='100%' disableCache={true}
        onReady={(handle) => { tree = Browser.tree = new Tree(handle, mtree, Browser); }}
        create={async (parent, d) => mtree.addNode(parent, `${parent}/${d.id}`, d)}
        remove={mtree.removeNode} update={mtree.updateNode} />);
    });
    sync = new TreeSync(Browser);
  });

  afterEach(() => {
    api.restore();
    Browser.Nodes = saved.Nodes;
    Browser.URL = saved.URL;
    Browser.tree = saved.tree;
    Browser.enable_disable_menus = saved.menus;
    Browser.Events = saved.Events;
    Browser.notifier = saved.notifier;
  });

  it('adds, removes and renames nodes and keeps what is expanded and selected', async () => {
    await open(...TABLES, 'alpha', 'Columns');
    const selected = find(...TABLES, 'alpha', 'Columns', 'id');
    await settle(() => tree.select(selected));

    tables = [table(16001, 'zeta'), table(16003, 'beta')];
    await run();

    expect(rows()).toEqual([
      'Servers', ' PG', '  Databases', '   db', '    Schemas', '     public',
      '      Tables', '       beta', '       zeta', '        Columns',
      '         id', '         name', '      Views', '   other',
      '  Login/Group Roles', '  Resource Groups',
    ]);
    expect(tree.selected()).toBe(selected);
    expect(Browser.enable_disable_menus).toHaveBeenCalled();
  });

  it('appends new columns and updates the data type of changed ones', async () => {
    await open(...TABLES, 'alpha', 'Columns');

    columns = [column(1, 'id', 'bigint'), column(2, 'name', 'text'), column(3, 'added', 'date')];
    await run(['ALTER TABLE']);

    const items = tree.children(find(...TABLES, 'alpha', 'Columns'));
    expect(items.map((c) => tree.itemData(c)._label)).toEqual(['id', 'name', 'added']);
    expect(items.map((c) => tree.itemData(c).info_label)).toEqual(['bigint', 'text', 'date']);
    expect(tree.DOMFrom(items[0]).querySelector('.info-label').textContent).toBe('bigint');
  });

  it('selects the collection when the selected node is dropped', async () => {
    await open(...TABLES);
    await settle(() => tree.select(find(...TABLES, 'gamma')));

    tables = [table(16001, 'alpha')];
    await run(['DROP TABLE']);

    expect(tree.selected()).toBe(find(...TABLES));
    expect(tree.children(find(...TABLES))).toHaveLength(1);
  });

  it('shows the first objects of an empty collection once each', async () => {
    tables = [];
    await open(...TABLES);
    expect(tree.children(find(...TABLES)) ?? []).toHaveLength(0);

    tables = [table(16001, 'alpha'), table(16002, 'beta')];
    await run();
    expect(tree.children(find(...TABLES)).map((c) => c.fileName)).toEqual(['alpha', 'beta']);

    tables = [];
    await run(['DROP TABLE']);
    expect(tree.children(find(...TABLES)) ?? []).toHaveLength(0);

    tables = [table(16003, 'gamma')];
    await run();
    expect(tree.children(find(...TABLES)).map((c) => c.fileName)).toEqual(['gamma']);
  });

  it('does not load the first objects of an empty collection again', async () => {
    let requests = 0;
    tables = [];
    await open(...TABLES);

    // Only the first request succeeds.
    tables = [table(16001, 'beta'), table(16002, 'alpha')];
    api.onGet('/browser/table/nodes/1/1/5/2200/').reply(
      () => (++requests === 1 ? [200, {data: _copy(tables)}] : [500]));
    await run();
    expect(tree.children(find(...TABLES)).map((c) => c.fileName)).toEqual(['alpha', 'beta']);
  });

  it('does not open a node again which is closed while others are added', async () => {
    const item = await open(...TABLES);
    const append = tree.append.bind(tree);
    // The user closes it after the first one.
    tree.append = async (...args) => {
      tree.append = append;
      await append(...args);
      await tree.close(item);
    };
    tables = [...tables, table(16003, 'new'), table(16004, 'other')];
    await run();
    expect(tree.isOpen(item)).toBe(false);

    await open(...TABLES);
    expect(tree.children(item).map((c) => c.fileName)).toEqual(['alpha', 'gamma', 'new', 'other']);
  });

  it('loads a collapsed node again only when it is opened', async () => {
    await open(...TABLES);
    await settle(() => tree.close(find(...TABLES)));

    tables = [table(16003, 'beta')];
    await run();
    expect(urls).not.toContain('/browser/table/nodes/1/1/5/2200/');
    expect(tree.isOpen(find(...TABLES))).toBe(false);

    await open(...TABLES);
    expect(tree.children(find(...TABLES)).map((c) => c.fileName)).toEqual(['beta']);
  });

  it('only updates the databases when a database is created', async () => {
    await open(...TABLES);

    databases = [...databases, node('database', 7, 1, 'new')];
    await run(['CREATE DATABASE']);

    expect(urls).toEqual(['/browser/database/nodes/1/1/']);
    expect(tree.children(find('Servers', 'PG', 'Databases')).map((c) => c.fileName))
      .toEqual(['db', 'new', 'other']);
    expect(tree.isOpen(find(...TABLES))).toBe(true);
  });

  it('makes a database expandable once it allows connections', async () => {
    databases = [node('database', 5, 1, 'db'), node('database', 6, 1, 'other', false)];
    await open(...TABLES);
    await settle(() => tree.select(find('Servers', 'PG', 'Databases', 'other')));

    databases = [node('database', 5, 1, 'db'), node('database', 6, 1, 'other')];
    await run(['ALTER DATABASE']);

    const other = find('Servers', 'PG', 'Databases', 'other');
    expect(other.type).toBe(FileType.Directory);
    expect(tree.selected()).toBe(other);
    expect(tree.isOpen(find(...TABLES))).toBe(true);

    databases = [node('database', 5, 1, 'db'), node('database', 6, 1, 'other', false)];
    await run(['ALTER DATABASE']);
    expect(find('Servers', 'PG', 'Databases', 'other').type).toBe(FileType.File);
    expect(tree.children(find('Servers', 'PG', 'Databases')).map((c) => c.fileName))
      .toEqual(['db', 'other']);
  });

  it('makes the only database expandable once it allows connections', async () => {
    databases = [node('database', 5, 1, 'db', false)];
    await open('Servers', 'PG', 'Databases');
    await settle(() => tree.select(find('Servers', 'PG', 'Databases', 'db')));

    databases = [node('database', 5, 1, 'db')];
    await run(['ALTER DATABASE']);

    const items = tree.children(find('Servers', 'PG', 'Databases'));
    expect(items.map((c) => c.type)).toEqual([FileType.Directory]);
    expect(tree.selected()).toBe(items[0]);
  });

  it('does not load the nodes again when all of them are replaced', async () => {
    let requests = 0;
    databases = [node('database', 5, 1, 'db', false)];
    await open('Servers', 'PG', 'Databases');

    // Only the first request succeeds.
    databases = [node('database', 5, 1, 'db'), node('database', 7, 1, 'new')];
    api.onGet('/browser/database/nodes/1/1/').reply(
      () => (++requests === 1 ? [200, {data: _copy(databases)}] : [500]));
    await run(['ALTER DATABASE']);

    expect(rows()).toEqual([
      'Servers', ' PG', '  Databases', '   db', '   new',
      '  Login/Group Roles', '  Resource Groups',
    ]);
    await open('Servers', 'PG', 'Databases', 'db');
    expect(rows()).toEqual([
      'Servers', ' PG', '  Databases', '   db', '    Schemas', '   new',
      '  Login/Group Roles', '  Resource Groups',
    ]);
  });

  it('does not wait for the update of another server', async () => {
    await open(...TABLES);
    api.onGet('/browser/table/nodes/1/1/5/2200/').reply(() => new Promise(() => {}));
    sync.sync(1, 5, ['CREATE TABLE']);

    let done = false;
    await settle(() => sync.sync(2, 5, ['CREATE TABLE']).then(() => { done = true; }));
    expect(done).toBe(true);
  });

  it('does nothing when the database has not been opened', async () => {
    await open('Servers', 'PG', 'Databases');
    await run();
    await run(['CREATE TABLE'], 99);
    expect(urls).toEqual([]);
  });

  it('shows and hides collections when the empty ones are hidden', async () => {
    const preferences = usePreferences.getState().data;
    usePreferences.setState({data: [{module: 'browser', name: 'show_empty_coll_nodes', value: false}]});
    const [tableColl, viewColl] = collections;
    const labels = () => tree.children(find(...TABLES.slice(0, -1))).map((c) => c.fileName);

    collections = [tableColl];
    await open(...TABLES);
    expect(labels()).toEqual(['Tables']);

    collections = [tableColl, viewColl];
    await run(['CREATE VIEW']);
    expect(labels()).toEqual(['Tables', 'Views']);
    expect(tree.isOpen(find(...TABLES))).toBe(true);

    collections = [tableColl];
    await run(['DROP VIEW']);
    expect(labels()).toEqual(['Tables']);
    usePreferences.setState({data: preferences});
  });

  describe('when the node is loaded by the user in the meantime', () => {
    const URL = '/browser/table/nodes/1/1/5/2200/';
    let requests;

    // Requests for the tables are answered when the test does so.
    beforeEach(() => {
      requests = [];
    });
    const holdRequests = () => api.onGet(URL).reply(() => new Promise((resolve) => {
      requests.push(() => resolve([200, {data: _copy(tables)}]));
    }));
    const answer = (idx) => settle(() => requests[idx]());

    const expectTables = (labels) => {
      const { root } = tree.tree.getModel();
      expect(root.branchSize).toBe(root.flattenedBranch.length);
      expect(tree.children(find(...TABLES)).map((c) => c.fileName)).toEqual(labels);
    };

    it('waits for a refresh', async () => {
      const item = await open(...TABLES);
      holdRequests();
      tables = [...tables, table(16003, 'new')];

      let done;
      await settle(() => { done = sync.sync(1, 5, ['CREATE TABLE']); });
      await settle(() => { done = Promise.all([done, tree.refresh(item)]); });
      await answer(0);
      await answer(1);
      await answer(2);
      await settle(() => done);
      expectTables(['alpha', 'gamma', 'new']);
    });

    it('waits for the node to open', async () => {
      await open(...TABLES.slice(0, -1));
      holdRequests();

      let done;
      await settle(() => { done = tree.open(find(...TABLES)); });
      await settle(() => { done = Promise.all([done, sync.sync(1, 5, ['CREATE TABLE'])]); });
      expect(requests).toHaveLength(1);
      await answer(0);
      await answer(1);
      await settle(() => done);
      expectTables(['alpha', 'gamma']);
    });

    it('can be refreshed after the update has added the first nodes', async () => {
      tables = [];
      const item = await open(...TABLES);
      holdRequests();
      tables = [table(16001, 'alpha')];

      let done;
      await settle(() => { done = sync.sync(1, 5, ['CREATE TABLE']); });
      await answer(0);
      await settle(() => { done = Promise.all([done, tree.refresh(item)]); });
      expect(requests).toHaveLength(2);
      await answer(1);
      await settle(() => done);
      expectTables(['alpha']);
    });

    it('loads the node again if it was closed', async () => {
      const item = await open(...TABLES);
      holdRequests();
      tables = [...tables, table(16003, 'new')];

      let done;
      await settle(() => { done = sync.sync(1, 5, ['CREATE TABLE']); });
      await settle(() => tree.close(item));
      await answer(0);
      await settle(() => done);
      await settle(() => { done = tree.open(item); });
      expect(requests).toHaveLength(2);
      await answer(1);
      await settle(() => done);
      expectTables(['alpha', 'gamma', 'new']);
    });
  });

  it('does not wait for ever for the nodes', async () => {
    await open(...TABLES);
    api.resetHistory();
    await run();
    expect(api.history.get.map((r) => r.timeout)).toEqual([30000, 30000]);
  });

  it('updates server-level collections discovered from node definitions', async () => {
    await open(...TABLES);
    await open('Servers', 'PG', 'Resource Groups');

    resourceGroups = [...resourceGroups, node('resource_group', 21, 1, 'analytics', false)];
    await run(['CREATE RESOURCE GROUP']);

    expect(urls).toEqual(['/browser/resource_group/nodes/1/1/']);
    expect(tree.children(find('Servers', 'PG', 'Resource Groups')).map((c) => c.fileName))
      .toEqual(['analytics', 'default_group']);
    expect(tree.isOpen(find(...TABLES))).toBe(true);
  });

  it('shows and hides server collections when empty ones are hidden', async () => {
    const preferences = usePreferences.getState().data;
    usePreferences.setState({data: [{module: 'browser', name: 'show_empty_coll_nodes', value: false}]});
    try {
      const [dbColl, roleColl, rgColl] = serverChildren;
      const labels = () => tree.children(find('Servers', 'PG')).map((c) => tree.itemData(c)._label);

      serverChildren = [dbColl, roleColl];
      await open(...TABLES);
      expect(labels()).toEqual(['Databases', 'Login/Group Roles']);

      // Creating the first resource group adds the previously hidden collection
      // while keeping unrelated expanded branches open.
      serverChildren = [dbColl, roleColl, rgColl];
      await run(['CREATE RESOURCE GROUP']);
      expect(labels()).toEqual(['Databases', 'Login/Group Roles', 'Resource Groups']);
      expect(tree.isOpen(find(...TABLES))).toBe(true);

      // Dropping the last resource group removes the now-empty collection.
      await open('Servers', 'PG', 'Resource Groups');
      serverChildren = [dbColl, roleColl];
      await run(['DROP RESOURCE GROUP']);
      expect(labels()).toEqual(['Databases', 'Login/Group Roles']);
      expect(tree.isOpen(find(...TABLES))).toBe(true);

      // When the server is collapsed, hidden collections are unloaded without fetching.
      await settle(() => tree.close(find('Servers', 'PG')));
      serverChildren = [dbColl, roleColl, rgColl];
      await run(['CREATE RESOURCE GROUP']);
      expect(urls).toEqual([]);
      await open('Servers', 'PG');
      expect(labels()).toEqual(['Databases', 'Login/Group Roles', 'Resource Groups']);
    } finally {
      usePreferences.setState({data: preferences});
    }
  });

  it('merges queued updates waiting for the same server and database', async () => {
    await open(...TABLES);
    await open('Servers', 'PG', 'Login/Group Roles');

    let firstStarted, releaseFirst;
    const started = new Promise((resolve) => { firstStarted = resolve; });
    let tableRequests = 0;
    api.onGet('/browser/table/nodes/1/1/5/2200/').reply(() => {
      tableRequests++;
      urls.push('/browser/table/nodes/1/1/5/2200/');
      if (tableRequests === 1) {
        firstStarted();
        return new Promise((resolve) => {
          releaseFirst = () => resolve([200, {data: _copy(tables)}]);
        });
      }
      return [200, {data: _copy(tables)}];
    });

    urls.length = 0;
    const p1 = sync.sync(1, 5, ['CREATE TABLE']);
    await started;

    tables = [...tables, table(16003, 'merged_table')];
    roles = [...roles, node('role', 11, 1, 'analyst', false)];
    const p2 = sync.sync(1, 5, ['CREATE TABLE']);
    const p3 = sync.sync(1, 5, ['ALTER TABLE']);
    const p4 = sync.sync(1, 5, ['CREATE ROLE']);
    const p5 = sync.sync(1, 5, ['DROP TABLE']);

    releaseFirst();
    await settle(() => Promise.all([p1, p2, p3, p4, p5]));

    // Five quick updates run as two passes (the running one + one merged pass).
    expect(tableRequests).toBe(2);
    expect(tree.children(find(...TABLES)).map((c) => c.fileName))
      .toEqual(['alpha', 'gamma', 'merged_table']);
    expect(tree.children(find('Servers', 'PG', 'Login/Group Roles')).map((c) => c.fileName))
      .toEqual(['analyst', 'postgres']);
  });

  it('skips branches hidden below a collapsed ancestor and reloads when opened', async () => {
    await open(...TABLES);
    await open('Servers', 'PG', 'Login/Group Roles');
    await settle(() => tree.close(find('Servers', 'PG', 'Databases')));

    tables = [...tables, table(16003, 'hidden_table')];
    await run(['CREATE TABLE']);
    expect(urls).toEqual([]);
    const { root } = tree.tree.getModel();
    expect(root.branchSize).toBe(root.flattenedBranch.length);

    await open(...TABLES);
    expect(tree.children(find(...TABLES)).map((c) => c.fileName))
      .toEqual(['alpha', 'gamma', 'hidden_table']);

    // Also skip when the server itself is collapsed.
    await settle(() => tree.close(find('Servers', 'PG')));
    roles = [...roles, node('role', 11, 1, 'hidden_role', false)];
    await run(['CREATE ROLE', 'CREATE TABLE']);
    expect(urls).toEqual([]);
    expect(root.branchSize).toBe(root.flattenedBranch.length);

    await open('Servers', 'PG', 'Login/Group Roles');
    expect(tree.children(find('Servers', 'PG', 'Login/Group Roles')).map((c) => c.fileName))
      .toEqual(['hidden_role', 'postgres']);
  });

  it('continues updating other collections after one request fails and reports once', async () => {
    await open(...TABLES, 'alpha', 'Columns');
    await open('Servers', 'PG', 'Databases', 'db', 'Schemas', 'public', 'Views');
    views = [node('view', 17001, 2200, 'new_view')];

    api.onGet('/browser/table/nodes/1/1/5/2200/').reply(
      500, {errormsg: 'permission denied'}, {'content-type': 'application/json'});
    await run(['CREATE TABLE', 'CREATE VIEW']);

    expect(tree.children(find(...TABLES))).toHaveLength(2);
    expect(urls).not.toContain('/browser/column/nodes/1/1/5/2200/16001/');
    expect(tree.children(find('Servers', 'PG', 'Databases', 'db', 'Schemas', 'public', 'Views'))
      .map((c) => c.fileName)).toEqual(['new_view']);
    expect(Browser.enable_disable_menus).toHaveBeenCalled();
    expect(Browser.notifier.errorText.mock.calls).toEqual([
      ['Failed to update the Object Explorer: permission denied'],
    ]);
    expect(console.error).toHaveBeenCalledTimes(1);
    console.error.mockClear();

    // Multiple failures in one update still produce a single notification.
    Browser.notifier.errorText.mockClear();
    api.onGet('/browser/view/nodes/1/1/5/2200/').reply(
      500, {errormsg: 'view read failed'}, {'content-type': 'application/json'});
    await run(['CREATE TABLE', 'CREATE VIEW']);
    expect(Browser.notifier.errorText.mock.calls).toEqual([
      ['Failed to update the Object Explorer: permission denied'],
    ]);
    expect(console.error).toHaveBeenCalledTimes(2);
    console.error.mockClear();
  });

  it('keeps the nodes and tells the user when they can not be fetched', async () => {
    await open(...TABLES, 'alpha', 'Columns');
    api.onGet('/browser/table/nodes/1/1/5/2200/').reply(
      500, {errormsg: 'permission denied'}, {'content-type': 'application/json'});
    await run();
    expect(tree.children(find(...TABLES))).toHaveLength(2);
    expect(urls).not.toContain('/browser/column/nodes/1/1/5/2200/16001/');
    expect(Browser.notifier.errorText.mock.calls).toEqual([
      ['Failed to update the Object Explorer: permission denied'],
    ]);
    expect(console.error).toHaveBeenCalledTimes(1);
    console.error.mockClear();
  });
});

function _collections(types) {
  return Object.fromEntries(types.map((type) => [
    `coll-${type}`, {node: type, is_collection: true, getNodeInfoLabel: () => null},
  ]));
}

function _copy(value) {
  return JSON.parse(JSON.stringify(value));
}
