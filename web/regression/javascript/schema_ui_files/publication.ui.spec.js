/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import PublicationSchema from '../../../pgadmin/browser/server_groups/servers/databases/publications/static/js/publication.ui';
import {genericBeforeEach, getCreateView, getEditView, getPropertiesView} from '../genericFunctions';

describe('PublicationSchema', ()=>{

  let schemaObj;
  let getInitData = ()=>Promise.resolve({});

  beforeEach(()=>{
    schemaObj = new PublicationSchema(
      {
        allTables: ()=>[],
        allSchemas:()=>[],
        getColumns: ()=>[],
        role: ()=>[],
      },
      {
        node_info: {
          connected: true,
          user: {id: 10, name: 'postgres', is_superuser: true, can_create_role: true, can_create_db: true},
          user_id: 1,
          username: 'postgres',
          version: 130005,
        },
      },
    );

    genericBeforeEach();
  });

  it('create', async ()=>{
    await getCreateView(schemaObj);
  });

  it('edit', async ()=>{
    await getEditView(schemaObj, getInitData);
  });

  it('properties', async ()=>{
    await getPropertiesView(schemaObj, getInitData);
  });

  it('pubtable disabled', ()=>{
    let disabled = _.find(schemaObj.fields, (f)=>f.id=='pubtable').disabled;
    let status = disabled({all_table: true});
    expect(status).toBe(true);
  });

  it('only_table readonly', ()=>{
    let readonly = _.find(schemaObj.fields, (f)=>f.id=='only_table').readonly;
    let status = readonly({all_table: true});
    expect(status).toBe(true);
  });

  it('pubschema disabled', ()=>{
    let disabled = _.find(schemaObj.fields, (f)=>f.id=='pubschema').disabled;
    let status = disabled({pubtable: [],all_table: true});
    expect(status).toBe(true);
  });

  it('pubtable and pubschema disabled for all sequences', ()=>{
    let pubtableDisabled = _.find(schemaObj.fields, (f)=>f.id=='pubtable').disabled;
    let pubschemaDisabled = _.find(schemaObj.fields, (f)=>f.id=='pubschema').disabled;
    let state = {pubtable: [{table_name: 'public.t1'}], pubschema: ['s1'], all_sequences: true};
    expect(pubtableDisabled(state)).toBe(true);
    expect(pubschemaDisabled(state)).toBe(true);
    expect(state.pubtable).toEqual([]);
    expect(state.pubschema).toBeUndefined();
  });

  it('except_tables disabled unless all tables', ()=>{
    let disabled = _.find(schemaObj.fields, (f)=>f.id=='except_tables').disabled;
    expect(disabled({all_table: false})).toBe(true);
    expect(disabled({all_table: true})).toBe(false);
  });

  it('except_tables cleared when all tables is switched off', ()=>{
    let depChange = _.find(schemaObj.fields, (f)=>f.id=='except_tables').depChange;
    expect(depChange({all_table: false, except_tables: ['public.t1']})).toEqual({except_tables: []});
    expect(depChange({all_table: true, except_tables: ['public.t1']})).toBeUndefined();
  });

});

