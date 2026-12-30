/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import pgAdmin from 'sources/pgadmin';
import SchemaView from '../../../pgadmin/static/js/SchemaView';
import BackupSchema, {getDefaultFileName, getSectionSchema, getTypeObjSchema, getSaveOptSchema, getDisabledOptionSchema, getMiscellaneousSchema, getExcludePatternsSchema} from '../../../pgadmin/tools/backup/static/js/backup.ui';
import { getCreateView, withBrowser } from '../genericFunctions';
import { act, render } from '@testing-library/react';


describe('getDefaultFileName', ()=>{
  it('has the extension of the format', ()=>{
    expect(getDefaultFileName('sales', 'custom')).toBe('sales.backup');
    expect(getDefaultFileName('sales', 'tar')).toBe('sales.tar');
    expect(getDefaultFileName('sales', 'plain')).toBe('sales.sql');
    expect(getDefaultFileName('sales', 'directory')).toBe('sales');
  });

  it('replaces the characters a file name can not have', ()=>{
    expect(getDefaultFileName('a/b\\c:d*"e"', 'custom')).toBe('a_b_c_d__e_.backup');
    expect(getDefaultFileName('विक्री 2026', 'plain')).toBe('विक्री 2026.sql');
  });

  it('replaces %, as the selected path is decoded as a URI', ()=>{
    expect(getDefaultFileName('a%20b', 'custom')).toBe('a_20b.backup');
    expect(getDefaultFileName('100%', 'custom')).toBe('100_.backup');
  });

  it('changes the names that Windows reserves for devices', ()=>{
    expect(getDefaultFileName('con', 'custom')).toBe('con_.backup');
    expect(getDefaultFileName('NUL', 'directory')).toBe('NUL_');
    expect(getDefaultFileName('com1.old', 'plain')).toBe('com1_.old.sql');
    expect(getDefaultFileName('contacts', 'custom')).toBe('contacts.backup');
  });

  it('is empty when there is no object name', ()=>{
    expect(getDefaultFileName('', 'custom')).toBe('');
    expect(getDefaultFileName(undefined, 'custom')).toBe('');
  });
});

describe('BackupSchema', ()=>{
  it('suggests a file name that follows the format', ()=>{
    const schema = new BackupSchema(
      ()=>null, ()=>null, ()=>null, ()=>null, ()=>null, ()=>null,
      {}, {}, null, 'backup_objects', {}, 'sales'
    );
    const { type } = schema.baseFields.find((f)=>f.id == 'file');
    expect(type({format: 'custom'}).controlProps.defaultFileName).toBe('sales.backup');
    expect(type({format: 'plain'}).controlProps.defaultFileName).toBe('sales.sql');
  });

  let backupSchemaObj = new BackupSchema(
    ()=> getSectionSchema(),
    ()=> getTypeObjSchema(),
    ()=> getSaveOptSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getDisabledOptionSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getMiscellaneousSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getExcludePatternsSchema(),
    {
      role: ()=>[],
      encoding: ()=>[],
    },
    {server: {version: 11000}},
    pgAdmin.pgBrowser,
    'backup_objects',
    []
  );

  it('create object backup', async ()=>{
    await getCreateView(backupSchemaObj);
  });


  let backupSelectedSchemaObj = new BackupSchema(
    ()=> getSectionSchema(),
    ()=> getTypeObjSchema(),
    ()=> getSaveOptSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getDisabledOptionSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getMiscellaneousSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getExcludePatternsSchema(),
    {
      role: ()=>[],
      encoding: ()=>[],
    },
    {server: {version: 11000}},
    pgAdmin.pgBrowser,
    'backup_objects',
    [{'id': 'public','name': 'public','icon': 'icon-schema', 'children': [{'id': 'public_table','name': 'table','icon': 'icon-coll-table','children': [{'id': 'public_test','name': 'test','icon': 'icon-table','schema': 'public','type': 'table','_name': 'public.test'}],'type': 'table','is_collection': true}],'is_schema': true}]
  );

  it('create selected object backup', async ()=>{
    const WithBrowser = withBrowser(SchemaView);
    await act(async ()=>{
      await render(<WithBrowser
        formType='dialog'
        schema={backupSelectedSchemaObj}
        viewHelperProps={{
          mode: 'create',
        }}
        onSave={()=>{/*This is intentional (SonarQube)*/}}
        onClose={()=>{/*This is intentional (SonarQube)*/}}
        onHelp={()=>{/*This is intentional (SonarQube)*/}}
        onDataChange={()=>{/*This is intentional (SonarQube)*/}}
        confirmOnCloseReset={false}
        hasSQL={false}
        disableSqlHelp={false}
        disableDialogHelp={false}
      />
      );
    });
  });


  let backupServerSchemaObj = new BackupSchema(
    ()=> getSectionSchema(),
    ()=> getTypeObjSchema(),
    ()=> getSaveOptSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getDisabledOptionSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getMiscellaneousSchema({nodeInfo: {server: {version: 11000}}}),
    ()=> getExcludePatternsSchema(),
    {
      role: ()=>[],
      encoding: ()=>[],
    },
    {server: {version: 11000}},
    {serverInfo: {}},
    'server',
    []
  );

  it('create server backup', async ()=>{
    await getCreateView(backupServerSchemaObj);
  });
});

