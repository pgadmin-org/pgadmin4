/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { skipSchemasOnSelectAll } from '../../../pgadmin/tools/grant_wizard/static/js/select_rows';

describe('Grant Wizard skipSchemasOnSelectAll', () => {
  const rows = [
    {object_type: 'Schema', name: 'app'},
    {object_type: 'Table', name: 't1'},
    {object_type: 'Sequence', name: 's1'},
    {object_type: 'Schema', name: 'public'},
  ];

  it('leaves the schemas out when everything is selected at once', () => {
    expect(skipSchemasOnSelectAll({}, {0: true, 1: true, 2: true, 3: true}, rows))
      .toEqual({1: true, 2: true});
  });

  it('keeps a schema that was already selected', () => {
    expect(skipSchemasOnSelectAll({0: true}, {0: true, 1: true, 2: true, 3: true}, rows))
      .toEqual({0: true, 1: true, 2: true});
  });

  it('lets a schema be selected on its own', () => {
    expect(skipSchemasOnSelectAll({}, {0: true}, rows)).toEqual({0: true});
    expect(skipSchemasOnSelectAll({1: true}, {0: true, 1: true}, rows))
      .toEqual({0: true, 1: true});
  });

  it('keeps the last row when it is ticked by hand', () => {
    expect(skipSchemasOnSelectAll({0: true, 1: true, 2: true}, {0: true, 1: true, 2: true, 3: true}, rows))
      .toEqual({0: true, 1: true, 2: true, 3: true});
  });

  it('does not touch a deselection', () => {
    expect(skipSchemasOnSelectAll({0: true, 1: true, 2: true, 3: true}, {}, rows)).toEqual({});
    expect(skipSchemasOnSelectAll({0: true, 1: true}, {1: true}, rows)).toEqual({1: true});
  });

  it('leaves the schemas out on a second Select All Rows click too', () => {
    const mixed = [
      {object_type: 'Schema', name: 'app'},
      {object_type: 'Table', name: 't1'},
      {object_type: 'Schema', name: 'public'},
    ];
    const first = skipSchemasOnSelectAll({}, {0: true, 1: true, 2: true}, mixed);
    expect(first).toEqual({1: true});
    // The second click adds only the two schemas left over from the first.
    expect(skipSchemasOnSelectAll(first, {0: true, 1: true, 2: true}, mixed))
      .toEqual({1: true});
  });

  it('selects the schemas when there is nothing else to select', () => {
    const onlySchemas = [{object_type: 'Schema'}, {object_type: 'Schema'}];
    expect(skipSchemasOnSelectAll({}, {0: true, 1: true}, onlySchemas))
      .toEqual({0: true, 1: true});
  });
});
