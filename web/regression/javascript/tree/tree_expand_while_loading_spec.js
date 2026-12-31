/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { render, act } from '@testing-library/react';
import pgAdmin from 'sources/pgadmin';
import { FileType } from 'react-aspen';
import { FileTreeX, TreeModelX } from '../../../pgadmin/static/js/components/PgTree';
import { Tree } from '../../../pgadmin/static/js/tree/tree';
import { ManageTreeNodes } from '../../../pgadmin/static/js/tree/tree_nodes';
import ErrorBoundary from '../../../pgadmin/static/js/helpers/ErrorBoundary';

jest.mock('react-virtualized-auto-sizer', () => ({
  AutoSizer: ({ renderProp }) => renderProp({ width: 300, height: 400 }),
}));

const rawItem = (id, label = id, inode = true) => ({
  type: inode ? FileType.Directory : FileType.File,
  name: label,
  metadata: { data: { _type: inode ? 'database' : 'table', id, label, _label: label } },
});

const deferred = () => {
  let resolve;
  const promise = new Promise((res) => { resolve = res; });
  return { promise, resolve };
};

const assertTreeConsistent = (model) => {
  const { root } = model;
  expect(root.branchSize).toBe(root.flattenedBranch.length);
  for (let i = 0; i < root.branchSize; i++) {
    expect(root.getFileEntryAtIndex(i)).toBeDefined();
  }
};

const flushTreeUpdate = async () => {
  // react-aspen debounces tree updates by 15ms (BATCHED_UPDATE_MAX_DEBOUNCE_MS).
  await act(async () => {
    await new Promise((res) => setTimeout(res, 30));
  });
};

describe('Object Explorer expand while loading', () => {
  let model, handle, tree, dbLoad, dbLoadStarted, dbItems, container;

  beforeEach(async () => {
    dbLoad = null;
    dbLoadStarted = null;
    dbItems = [
      rawItem('schemas', 'Schemas'),
      rawItem('casts', 'Casts'),
      rawItem('extensions', 'Extensions'),
    ];

    model = new TreeModelX({
      pathStyle: 'unix',
      getItems: async (path) => {
        if (path === '/browser') {
          return [
            rawItem('db_1', 'postgres'),
            rawItem('db_2', 'other'),
          ];
        }
        if (path === '/browser/db_1' || path === '/browser/postgres') {
          if (dbLoadStarted) {
            dbLoadStarted.resolve();
          }
          if (dbLoad) {
            return dbLoad.promise;
          }
          return dbItems;
        }
        return [];
      },
      sortComparator: () => 0,
    }, '/browser');

    await model.root.ensureLoaded();

    let readyHandle;
    const rendered = render(
      <FileTreeX
        model={model}
        height={400}
        disableCache={true}
        onReady={(h) => { readyHandle = h; }}
        create={jest.fn()}
        update={jest.fn()}
        remove={jest.fn().mockResolvedValue(true)}
      />
    );
    const mtree = new ManageTreeNodes();
    mtree.init('/browser');
    container = rendered.container;
    handle = readyHandle;
    tree = new Tree(handle, mtree, { Nodes: {} });
    pgAdmin.Browser.tree = tree;
  });

  const getDbNode = () => model.root.children.find((c) => c.fileName === 'postgres');

  it('open, close, open while loading ends open with consistent rows', async () => {
    const db = getDbNode();
    dbLoad = deferred();
    dbLoadStarted = deferred();

    const p1 = tree.open(db);
    await dbLoadStarted.promise;
    await tree.close(db);
    const p2 = tree.open(db);
    // Let toggleDirectory pass its beforeopen await into openDirectory.
    await Promise.resolve();

    dbLoad.resolve(dbItems);
    await act(async () => {
      await Promise.all([p1, p2]);
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(true);
    expect(model.root.branchSize).toBe(5);
    assertTreeConsistent(model);
  });

  it('open, close, open, close while loading ends closed with consistent rows', async () => {
    const db = getDbNode();
    dbLoad = deferred();
    dbLoadStarted = deferred();

    const p1 = tree.open(db);
    await dbLoadStarted.promise;
    await tree.close(db);
    const p2 = tree.open(db);
    await Promise.resolve();
    await tree.close(db);

    dbLoad.resolve(dbItems);
    await act(async () => {
      await Promise.all([p1, p2]);
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(false);
    expect(model.root.branchSize).toBe(2);
    assertTreeConsistent(model);
  });

  it('refresh while loading ends open with consistent rows', async () => {
    const db = getDbNode();
    dbLoad = deferred();
    dbLoadStarted = deferred();

    const p1 = tree.open(db);
    await dbLoadStarted.promise;
    const pRefresh = tree.refresh(db);

    dbLoad.resolve(dbItems);
    await act(async () => {
      await Promise.all([p1, pRefresh]);
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(true);
    expect(model.root.branchSize).toBe(5);
    assertTreeConsistent(model);
  });

  it('handles normal open, close, and reopen after loading', async () => {
    const db = getDbNode();
    dbLoad = deferred();

    const p1 = tree.open(db);
    dbLoad.resolve(dbItems);
    await act(async () => {
      await p1;
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(true);
    expect(model.root.branchSize).toBe(5);
    assertTreeConsistent(model);

    await act(async () => {
      await tree.close(db);
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(false);
    expect(model.root.branchSize).toBe(2);
    assertTreeConsistent(model);

    await act(async () => {
      await tree.open(db);
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(true);
    expect(model.root.branchSize).toBe(5);
    assertTreeConsistent(model);
  });

  it('handles toggleDirectory (click/keyboard) open, close, open while loading', async () => {
    const db = getDbNode();
    dbLoad = deferred();
    dbLoadStarted = deferred();

    const p1 = handle.toggleDirectory(db);
    await dbLoadStarted.promise;
    const p2 = handle.toggleDirectory(db);
    await p2;
    const p3 = handle.toggleDirectory(db);
    await Promise.resolve();

    dbLoad.resolve(dbItems);
    await act(async () => {
      await Promise.all([p1, p2, p3]);
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(true);
    expect(model.root.branchSize).toBe(5);
    assertTreeConsistent(model);
    expect(container.querySelector('.file-tree')).not.toBeNull();
  });

  it('handles openDirectory/closeDirectory (keyboard) open, close, open, close while loading', async () => {
    const db = getDbNode();
    dbLoad = deferred();
    dbLoadStarted = deferred();

    const p1 = handle.openDirectory(db);
    await dbLoadStarted.promise;
    handle.closeDirectory(db);
    const p2 = handle.openDirectory(db);
    handle.closeDirectory(db);

    dbLoad.resolve(dbItems);
    await act(async () => {
      await Promise.all([p1, p2]);
    });
    await flushTreeUpdate();

    expect(db.expanded).toBe(false);
    expect(model.root.branchSize).toBe(2);
    assertTreeConsistent(model);
  });

  it('ErrorBoundary catches a render error without unmounting the parent', () => {
    const origImpl = console.error.getMockImplementation();
    console.error.mockImplementation(() => {/* expected render error */});
    try {
      const BrokenTree = () => {
        throw new TypeError('Cannot read properties of undefined (reading \'constructor\')');
      };

      const { getByText } = render(
        <div>
          <span>Main Panel</span>
          <ErrorBoundary>
            <BrokenTree />
          </ErrorBoundary>
        </div>
      );

      expect(getByText('Main Panel')).toBeTruthy();
      expect(getByText('Something went wrong.')).toBeTruthy();
      expect(console.error).toHaveBeenCalled();
    } finally {
      console.error.mockImplementation(origImpl);
      console.error.mockClear();
    }
  });
});
