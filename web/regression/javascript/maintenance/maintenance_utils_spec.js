/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import {getMaintenanceExtraData} from '../../../pgadmin/tools/maintenance/static/js/maintenance_utils';

describe('getMaintenanceExtraData', ()=>{
  // Tree hierarchies as getTreeNodeHierarchy builds them: the selected
  // partition is filed under 'partition', and its ancestor table, or an
  // ancestor partition of the selected node, under 'table'.
  const database = {_type: 'database', _label: 'db'};
  const schema = {_type: 'schema', _label: 'public'};
  const parent = {_type: 'table', _label: 'parent'};
  const part = (label, schemaName)=>({
    _type: 'partition', _label: label, schema_name: schemaName,
  });

  it.each([
    ['a table', {database, schema, table: parent},
      {schema: 'public', table: 'parent'}],
    ['a partition', {database, schema, table: parent,
      partition: part('child', 'public')},
    {schema: 'public', table: 'child'}],
    ['a partition in another schema', {database, schema, table: parent,
      partition: part('child', 'other')},
    {schema: 'other', table: 'child'}],
    ['a sub-partition', {database, schema, table: part('mid', 'public'),
      partition: part('leaf', 'other')},
    {schema: 'other', table: 'leaf'}],
    ['an index on a partition in another schema', {database, schema,
      table: part('child', 'other'), index: {_type: 'index', _label: 'idx'}},
    {schema: 'other', table: 'child', index: 'idx'}],
    ['a materialized view', {database, schema,
      mview: {_type: 'mview', _label: 'mv'}},
    {schema: 'public', table: 'mv'}],
    ['a schema', {database, schema}, {schema: 'public'}],
  ])('targets %s', (_desc, treeInfo, expected)=>{
    expect(getMaintenanceExtraData(treeInfo)).toEqual({
      database: 'db', save_btn_icon: 'done', ...expected,
    });
  });
});
