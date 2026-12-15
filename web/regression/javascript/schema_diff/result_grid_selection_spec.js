/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { deselectResultRows } from '../../../pgadmin/tools/schema_diff/static/js/components/ResultGridComponent';

function buildLeafRow({ id, parentId, rootId, siblings, dependencieRowIds = [] }) {
  return {
    id,
    dependencieRowIds,
    metadata: {
      parentId,
      rootId,
      children: siblings.map((sibId) => `${sibId}`),
    },
  };
}

describe('deselectResultRows', () => {
  it('keeps a shared parent selected when one of two FK children is deselected', () => {
    const rootId = 100;
    const tablesId = 200;
    const siblingIds = [1, 2, 3];

    const parentP = buildLeafRow({ id: 1, parentId: tablesId, rootId, siblings: siblingIds });
    const childA = buildLeafRow({
      id: 2, parentId: tablesId, rootId, siblings: siblingIds, dependencieRowIds: ['1'],
    });
    const childB = buildLeafRow({
      id: 3, parentId: tablesId, rootId, siblings: siblingIds, dependencieRowIds: ['1'],
    });

    const gridData = [
      {
        id: rootId,
        children: [
          {
            id: tablesId,
            children: [parentP, childA, childB],
            metadata: {
              parentId: rootId,
              children: [`${tablesId}`],
              subChildren: ['1', '2', '3'],
              dependencies: ['1'],
            },
          },
        ],
      },
    ];

    // Simulate "Select All", then untick childA.
    const selected = [`${rootId}`, `${tablesId}`, '1', '2', '3'];
    deselectResultRows(childA, selected, gridData);

    expect(selected).toEqual(['1', '3']);

    // Unticking the last remaining child removes both childB and parentP.
    deselectResultRows(childB, selected, gridData);

    expect(selected).toEqual([]);
  });

  it('deselects the parent when the sole selected FK child is deselected', () => {
    const rootId = 100;
    const tablesId = 200;
    const siblingIds = [1, 2];

    const parentP = buildLeafRow({ id: 1, parentId: tablesId, rootId, siblings: siblingIds });
    const childA = buildLeafRow({
      id: 2, parentId: tablesId, rootId, siblings: siblingIds, dependencieRowIds: ['1'],
    });

    const gridData = [
      {
        id: rootId,
        children: [
          {
            id: tablesId,
            children: [parentP, childA],
          },
        ],
      },
    ];

    const selected = ['1', '2'];
    deselectResultRows(childA, selected, gridData);

    expect(selected).toEqual([]);
  });

  it('keeps shared dependencies selected when deselecting a collection row', () => {
    const rootId = 100;
    const typesId = 201;
    const tablesId = 202;
    const funcsId = 203;
    const collectionIds = [`${typesId}`, `${tablesId}`, `${funcsId}`];

    const sharedType = buildLeafRow({ id: 10, parentId: typesId, rootId, siblings: [10] });
    const tableA = buildLeafRow({
      id: 20, parentId: tablesId, rootId, siblings: [20], dependencieRowIds: ['10'],
    });
    const funcF = buildLeafRow({
      id: 30, parentId: funcsId, rootId, siblings: [30], dependencieRowIds: ['10'],
    });

    const typesCollection = {
      id: typesId,
      children: [sharedType],
      metadata: {
        parentId: rootId,
        children: collectionIds,
        subChildren: ['10'],
        dependencies: [],
      },
    };
    const tablesCollection = {
      id: tablesId,
      children: [tableA],
      metadata: {
        parentId: rootId,
        children: collectionIds,
        subChildren: ['20'],
        dependencies: ['10'],
      },
    };
    const funcsCollection = {
      id: funcsId,
      children: [funcF],
      metadata: {
        parentId: rootId,
        children: collectionIds,
        subChildren: ['30'],
        dependencies: ['10'],
      },
    };

    const gridData = [
      {
        id: rootId,
        children: [typesCollection, tablesCollection, funcsCollection],
      },
    ];

    // Select all, then deselect Tables: sharedType must stay selected for funcF.
    const selected = [`${rootId}`, `${typesId}`, `${tablesId}`, `${funcsId}`, '10', '20', '30'];
    deselectResultRows(tablesCollection, selected, gridData);

    expect(selected).toEqual([`${typesId}`, `${funcsId}`, '10', '30']);

    // Now deselect Functions: sharedType has no remaining dependents and is removed.
    deselectResultRows(funcsCollection, selected, gridData);

    expect(selected).toEqual([`${typesId}`]);
  });
});
