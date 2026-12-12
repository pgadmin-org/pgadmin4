/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import BaseUISchema from '../../../pgadmin/static/js/SchemaView/base_schema.ui';
import _ from 'lodash';
import CheckConstraintSchema from '../../../pgadmin/browser/server_groups/servers/databases/schemas/tables/constraints/check_constraint/static/js/check_constraint.ui';
import {addNewDatagridRow, genericBeforeEach, getCreateView, getEditView, getPropertiesView} from '../genericFunctions';

class SchemaInColl extends BaseUISchema {
  constructor() {
    super();
  }

  get baseFields() {
    return [{
      id: 'collection', label: '', type: 'collection',
      schema: new CheckConstraintSchema(),
      editable: false,
      canAdd: true, canEdit: false, canDelete: true, hasRole: true,
      columns : ['name', 'consrc'],
    }];
  }
}

function getFieldDepChange(schema, id) {
  return _.find(schema.fields, (f)=>f.id==id)?.depChange;
}

describe('CheckConstraintSchema', ()=>{

  let createSchemaObj = () => new CheckConstraintSchema();
  let schemaObj = createSchemaObj();
  let getInitData = ()=>Promise.resolve({});





  beforeEach(()=>{
    genericBeforeEach();
  });

  it('create', async ()=>{
    await getCreateView(createSchemaObj());
  });

  it('edit', async ()=>{
    await getEditView(createSchemaObj(), getInitData);
  });

  it('properties', async ()=>{
    await getPropertiesView(createSchemaObj(), getInitData);
  });

  it('create collection', async ()=>{
    let schemaCollObj = new SchemaInColl();
    const {ctrl, user} = await getCreateView(schemaCollObj);
    /* Make sure you hit every corner */

    await addNewDatagridRow(user, ctrl);
  });

  it('depChange', ()=>{
    let state = {name: ''};

    expect(getFieldDepChange(schemaObj, 'comment')(state)).toEqual({
      comment: '',
    });

    /* If partitioned table */
    schemaObj.top = {
      sessData: {
        is_partitioned: true,
      }
    };
    expect(getFieldDepChange(schemaObj, 'connoinherit')(state)).toEqual({
      connoinherit: false,
    });
    schemaObj.top = null;
  });

  it('a check constraint that is not enforced is not validated', ()=>{
    let field = _.find(schemaObj.fields, (f)=>f.id=='convalidated');

    expect(field.depChange({conenforced: false, convalidated: false})).toEqual({
      convalidated: true,
    });
    expect(field.depChange({conenforced: true})).toBeUndefined();
    expect(field.readonly({conenforced: false})).toBe(true);
  });

  it('the enforced switch is read-only for an existing check constraint', ()=>{
    let field = _.find(schemaObj.fields, (f)=>f.id=='conenforced');

    expect(field.readonly.call(schemaObj, {})).toBe(false);
    expect(field.readonly.call(schemaObj, {oid: 1234})).toBe(true);
  });

  it('the enforced switch is editable for an existing check constraint on PostgreSQL 19', ()=>{
    let pg19Obj = new CheckConstraintSchema({server: {version: 190000}});
    let field = _.find(pg19Obj.fields, (f)=>f.id=='conenforced');

    expect(field.readonly({})).toBe(false);
    expect(field.readonly({oid: 1234})).toBe(false);

    /* In the table dialog, the server version comes from the table */
    let inTableObj = new CheckConstraintSchema();
    inTableObj.top = {getServerVersion: ()=>190000};
    field = _.find(inTableObj.fields, (f)=>f.id=='conenforced');
    expect(field.readonly({oid: 1234})).toBe(false);
    inTableObj.top = {getServerVersion: ()=>180000};
    expect(field.readonly({oid: 1234})).toBe(true);
  });

  it('enforcing an existing check constraint again restores its validation', ()=>{
    let pg19Obj = new CheckConstraintSchema({server: {version: 190000}});
    let field = _.find(pg19Obj.fields, (f)=>f.id=='convalidated');

    pg19Obj.state = {initData: {oid: 1234, conenforced: true, convalidated: false}};
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: true}, ['conenforced']))
      .toEqual({convalidated: false});
    expect(field.readonly({oid: 1234, conenforced: true, convalidated: false})).toBe(true);

    pg19Obj.state = {initData: {oid: 1234, conenforced: true, convalidated: true}};
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: true}, ['conenforced']))
      .toEqual({convalidated: true});
    expect(field.readonly({oid: 1234, conenforced: true, convalidated: true})).toBe(false);

    /* Changing the switch itself is left alone */
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: false}, ['convalidated']))
      .toBeUndefined();
  });

  it('enforcing a check constraint that was not enforced validates it', ()=>{
    let pg19Obj = new CheckConstraintSchema({server: {version: 190000}});
    let field = _.find(pg19Obj.fields, (f)=>f.id=='convalidated');

    pg19Obj.state = {initData: {oid: 1234, conenforced: false, convalidated: true}};
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: true}, ['conenforced']))
      .toEqual({convalidated: false});
    expect(field.readonly({oid: 1234, conenforced: true, convalidated: false})).toBe(true);
  });

  it('finds the original check constraint in the table dialog', ()=>{
    let inTableObj = new CheckConstraintSchema();
    inTableObj.top = {
      origData: {check_constraint: [{oid: 1234, conenforced: false}]},
    };
    expect(inTableObj.getOrigData({oid: 1234})).toEqual({oid: 1234, conenforced: false});
    expect(inTableObj.getOrigData({oid: 5678})).toEqual({});
  });

  it('validate', ()=>{
    expect(schemaObj.validate()).toBe(false);
  });
});

