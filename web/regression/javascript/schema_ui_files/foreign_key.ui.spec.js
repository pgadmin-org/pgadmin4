/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import { SCHEMA_STATE_ACTIONS } from '../../../pgadmin/static/js/SchemaView';
import BaseUISchema from '../../../pgadmin/static/js/SchemaView/base_schema.ui';
import _ from 'lodash';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import * as nodeAjax from '../../../pgadmin/browser/static/js/node_ajax';
import { getNodeForeignKeySchema } from '../../../pgadmin/browser/server_groups/servers/databases/schemas/tables/constraints/foreign_key/static/js/foreign_key.ui';
import TableSchema from '../../../pgadmin/browser/server_groups/servers/databases/schemas/tables/static/js/table.ui';
import {addNewDatagridRow, genericBeforeEach, getCreateView, getEditView, getPropertiesView} from '../genericFunctions';

class SchemaInColl extends BaseUISchema {
  constructor(schemaObj) {
    super();
    this.schemaObj = schemaObj;
  }

  get baseFields() {
    return [{
      id: 'collection', label: '', type: 'collection',
      schema: this.schemaObj,
      editable: false,
      canAdd: true, canEdit: false, canDelete: true, hasRole: true,
      columns : ['name', 'columns','references_table_name'],
    }];
  }
}

function getFieldDepChange(schema, id) {
  return _.find(schema.fields, (f)=>f.id==id)?.depChange;
}

describe('ForeignKeySchema', ()=>{

  let schemaObj;
  let getInitData = ()=>Promise.resolve({});

  beforeAll(()=>{
    jest.spyOn(nodeAjax, 'getNodeAjaxOptions').mockReturnValue(Promise.resolve([]));
    jest.spyOn(nodeAjax, 'getNodeListByName').mockReturnValue(Promise.resolve([]));
  });

  beforeEach(()=>{
    // A fresh schema per test, as each dialog gets in the product; the
    // properties view mutates its fields (helpMessage), which would otherwise
    // leak into the grid cells rendered by later tests.
    schemaObj = getNodeForeignKeySchema({}, {}, {Nodes: {table: {}}});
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

  it('create collection', async ()=>{
    let schemaCollObj = new SchemaInColl(schemaObj);
    const {ctrl, user} = await getCreateView(schemaCollObj);
    /* Make sure you hit every corner */
    await addNewDatagridRow(user, ctrl);
  });

  it('changeColumnOptions', ()=>{
    jest.spyOn(schemaObj.fkHeaderSchema, 'changeColumnOptions');
    let columns = [{label: 'label', value: 'value'}];
    schemaObj.changeColumnOptions(columns);
    expect(schemaObj.fkHeaderSchema.changeColumnOptions).toHaveBeenCalledWith(columns);
  });

  describe('ForeignKeyHeaderSchema', ()=>{
    it('getNewData', ()=>{
      schemaObj.fkHeaderSchema.refTables = [
        {label: 'tab1', value: 140391},
        {label: 'tab2', value: 180191},
      ];

      expect(schemaObj.fkHeaderSchema.getNewData({
        local_column: 'lid',
        referenced: 'rid',
        references: 140391,
      })).toEqual({
        local_column: 'lid',
        referenced: 'rid',
        references: 140391,
        references_table_name: 'tab1',
      });
    });
  });

  it('depChange', ()=>{
    let state = {columns: [{local_column: 'id'}]};
    let actionObj = {
      path: ['name'],
      oldState: {
        name: 'fkname',
      }
    };

    state.autoindex = true;
    state.name = 'fkname';
    expect(getFieldDepChange(schemaObj, 'autoindex')(state, null, null, actionObj)).toEqual({
      coveringindex: 'fki_fkname'
    });

    state.name = 'fknamenew';
    state.coveringindex = 'fki_fkname';
    actionObj.oldState.name = 'fkname';
    expect(getFieldDepChange(schemaObj, 'autoindex')(state, null, null, actionObj)).toEqual({
      coveringindex: 'fki_fknamenew'
    });

    state.autoindex = false;
    expect(getFieldDepChange(schemaObj, 'autoindex')(state, null, null, actionObj)).toEqual({
      coveringindex: ''
    });

    state.hasindex = true;
    expect(getFieldDepChange(schemaObj, 'autoindex')(state, null, null, actionObj)).toEqual({});

    state.oid = 140391;
    expect(getFieldDepChange(schemaObj, 'autoindex')(state, null, null, actionObj)).toEqual({});

    state.oid = null;
    schemaObj.top = new TableSchema({}, null);
    expect(getFieldDepChange(schemaObj, 'autoindex')(state, null, null, actionObj)).toEqual({
      autoindex: false,
      coveringindex: '',
    });

    state.name = '';
    expect(getFieldDepChange(schemaObj, 'comment')(state)).toEqual({
      comment: '',
    });

    expect(getFieldDepChange(schemaObj, 'columns')(state, ['columns', 0], null, {
      type: SCHEMA_STATE_ACTIONS.DELETE_ROW,
      oldState: {
        columns: [
          {name: 'id'}
        ],
      },
      path: ['columns'],
      value: 0,
    })).toEqual({
      columns: [],
    });

    expect(getFieldDepChange(schemaObj, 'columns')(state, ['columns', 0], {
      columns: [
        {name: 'id123'}
      ],
    }, {
      type: SCHEMA_STATE_ACTIONS.SET_VALUE,
      oldState: {
        columns: [
          {name: 'id'}
        ],
      },
      path: ['columns', 0, 'name'],
      value: 'id123',
    })).toEqual({
      columns: [{local_column: 'id123'}],
    });


  });

  describe('confdelsetcols (ON DELETE SET NULL / SET DEFAULT column list)', ()=>{
    const field = ()=>_.find(schemaObj.fields, (f)=>f.id=='confdelsetcols');
    const base = ()=>({
      confdeltype: 'n', conperiod: false,
      columns: [{local_column: 'tenant_id'}, {local_column: 'author_id'}],
      confdelsetcols: ['author_id'],
    });

    it('is offered from PostgreSQL 15 only', ()=>{
      expect(field().min_version).toBe(150000);
    });

    it('lists the columns of the key as options', ()=>{
      const t = field().type(base());
      expect(t.type).toBe('select');
      expect(t.controlProps.multiple).toBe(true);
      expect(t.options).toEqual([
        {label: 'tenant_id', value: 'tenant_id'},
        {label: 'author_id', value: 'author_id'},
      ]);
    });

    it('reloads its options when the columns of the key change', ()=>{
      const before = field().type(base());
      const after = field().type({
        ...base(), columns: [...base().columns, {local_column: 'extra_id'}],
      });
      expect(after.options.map((o)=>o.value)).toEqual(['tenant_id', 'author_id', 'extra_id']);
      expect(after.optionsReloadBasis).not.toEqual(before.optionsReloadBasis);
      expect(field().type(base()).optionsReloadBasis).toEqual(before.optionsReloadBasis);
    });

    it('is disabled unless the action is SET NULL or SET DEFAULT', ()=>{
      expect(field().disabled({...base(), confdeltype: 'n'})).toBe(false);
      expect(field().disabled({...base(), confdeltype: 'd'})).toBe(false);
      ['a', 'r', 'c'].forEach((t)=>{
        expect(field().disabled({...base(), confdeltype: t})).toBe(true);
      });
    });

    it('keeps the list while it is valid', ()=>{
      expect(field().depChange(base())).toEqual({});
    });

    it.each(['a', 'r', 'c'])('is cleared when the action changes to %s', (t)=>{
      expect(field().depChange({...base(), confdeltype: t})).toEqual({confdelsetcols: []});
    });

    it('is cleared for a PERIOD foreign key', ()=>{
      expect(field().depChange({...base(), conperiod: true})).toEqual({confdelsetcols: []});
    });

    it('drops columns that are no longer part of the key', ()=>{
      expect(field().depChange({
        ...base(), columns: [{local_column: 'tenant_id'}],
        confdelsetcols: ['author_id', 'tenant_id'],
      })).toEqual({confdelsetcols: ['tenant_id']});
    });

    it('is left alone on an existing foreign key', ()=>{
      expect(field().depChange({...base(), oid: 140391, confdeltype: 'a'})).toEqual({});
    });

    describe('inside the table dialog', ()=>{
      beforeEach(()=>{
        schemaObj.top = new TableSchema({}, null);
      });

      const tableState = (names)=>({columns: names.map((name)=>({name}))});

      it('follows a renamed table column', ()=>{
        const state = base();
        const ret = getFieldDepChange(schemaObj, 'columns')(
          state, ['columns', 1, 'name'],
          {columns: [{name: 'tenant_id'}, {name: 'writer_id'}]}, {
            type: SCHEMA_STATE_ACTIONS.SET_VALUE,
            oldState: tableState(['tenant_id', 'author_id']),
            path: ['columns', 1, 'name'],
            value: 'writer_id',
          });
        expect(ret.columns.map((c)=>c.local_column)).toEqual(['tenant_id', 'writer_id']);
        expect(ret.confdelsetcols).toEqual(['writer_id']);
      });

      it('drops a deleted table column', ()=>{
        const state = base();
        const ret = getFieldDepChange(schemaObj, 'columns')(
          state, ['columns'], null, {
            type: SCHEMA_STATE_ACTIONS.DELETE_ROW,
            oldState: tableState(['tenant_id', 'author_id']),
            path: ['columns'],
            value: 1,
          });
        expect(ret.columns.map((c)=>c.local_column)).toEqual(['tenant_id']);
        expect(ret.confdelsetcols).toEqual([]);
      });

      it('leaves the list alone when another column changes', ()=>{
        const ret = getFieldDepChange(schemaObj, 'columns')(
          base(), ['columns', 0, 'name'],
          {columns: [{name: 'tenant_x'}, {name: 'author_id'}]}, {
            type: SCHEMA_STATE_ACTIONS.SET_VALUE,
            oldState: tableState(['tenant_id', 'author_id']),
            path: ['columns', 0, 'name'],
            value: 'tenant_x',
          });
        expect(ret).not.toHaveProperty('confdelsetcols');
      });

      it('follows a renamed column on an existing foreign key', ()=>{
        const ret = getFieldDepChange(schemaObj, 'columns')(
          {...base(), oid: 140391}, ['columns', 1, 'name'],
          {columns: [{name: 'tenant_id'}, {name: 'writer_id'}]}, {
            type: SCHEMA_STATE_ACTIONS.SET_VALUE,
            oldState: tableState(['tenant_id', 'author_id']),
            path: ['columns', 1, 'name'],
            value: 'writer_id',
          });
        expect(ret.columns.map((c)=>c.local_column)).toEqual(['tenant_id', 'writer_id']);
        expect(ret.confdelsetcols).toEqual(['writer_id']);
      });

      it('drops a deleted column from an existing foreign key', ()=>{
        const ret = getFieldDepChange(schemaObj, 'columns')(
          {...base(), oid: 140391}, ['columns'], null, {
            type: SCHEMA_STATE_ACTIONS.DELETE_ROW,
            oldState: tableState(['tenant_id', 'author_id']),
            path: ['columns'],
            value: 1,
          });
        expect(ret.confdelsetcols).toEqual([]);
      });
    });

    it('is read-only on an existing foreign key', ()=>{
      expect(field().readonly({...base(), oid: 140391})).toBe(true);
    });
  });

  it.each([false, true])('table column addition preserves mappings and header (initialized: %s)', (initialized)=>{
    schemaObj.top = new TableSchema({}, null);
    let state = {oid: 140391, columns: [
      {local_column: 'id', references: 180191, referenced: 'rid'},
      {local_column: 'other', references: 180191, referenced: 'other_id'},
    ]};
    let original = _.cloneDeep(state);
    if(initialized) {
      schemaObj.fkHeaderSchema.state = {
        initData: {references: 180191, _disable_references: false},
        data: {references: 190191},
      };
    }
    let headerState = _.cloneDeep(schemaObj.fkHeaderSchema.state);

    expect(getFieldDepChange(schemaObj, 'columns')(state, ['columns'], null, {
      type: SCHEMA_STATE_ACTIONS.ADD_ROW,
      path: ['columns'],
    })).toEqual({columns: original.columns});
    expect(state).toEqual(original);
    expect(schemaObj.fkHeaderSchema.state).toEqual(headerState);
  });

  it.each([false, true])('mapping addition captures the reference and locks the header (in table: %s)', (inTable)=>{
    if(inTable) {
      schemaObj.top = new TableSchema({}, null);
    }
    schemaObj.fkHeaderSchema.state = {
      initData: {references: null, _disable_references: false},
      data: {references: 180191},
    };
    let state = {columns: [{local_column: 'id', referenced: 'rid'}]};
    let path = inTable ? ['foreign_key', 0, 'columns'] : ['columns'];

    expect(getFieldDepChange(schemaObj, 'columns')(state, path, null, {
      type: SCHEMA_STATE_ACTIONS.ADD_ROW,
      path,
    })).toEqual({columns: state.columns});
    expect(schemaObj.fkHeaderSchema.origData).toEqual({
      references: 180191, _disable_references: true,
    });
  });

  it('a foreign key that is not enforced cannot be validated', ()=>{
    let field = _.find(schemaObj.fields, (f)=>f.id=='convalidated');

    expect(field.depChange({conenforced: false, convalidated: true})).toEqual({
      convalidated: false,
    });
    expect(field.depChange({conenforced: true})).toBeUndefined();
    expect(field.readonly({conenforced: false})).toBe(true);
    expect(field.readonly({conenforced: true})).toBe(false);
  });

  it('enforcing an existing foreign key again restores its validation', ()=>{
    let field = _.find(schemaObj.fields, (f)=>f.id=='convalidated');

    schemaObj.state = {initData: {oid: 1234, conenforced: true, convalidated: true}};
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: false}, ['conenforced']))
      .toEqual({convalidated: true});
    expect(field.readonly({oid: 1234, conenforced: true})).toBe(true);

    schemaObj.state = {initData: {oid: 1234, conenforced: true, convalidated: false}};
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: false}, ['conenforced']))
      .toEqual({convalidated: false});
    expect(field.readonly({oid: 1234, conenforced: true})).toBe(false);
  });

  it('validating an existing NOT VALID foreign key is not undone', ()=>{
    let field = _.find(schemaObj.fields, (f)=>f.id=='convalidated');

    schemaObj.state = {initData: {oid: 1234, conenforced: true, convalidated: false}};
    // SchemaView calls depChange when Validated? itself changes.
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: true}, ['convalidated']))
      .toBeUndefined();
    expect(field.readonly({oid: 1234, conenforced: true, convalidated: true})).toBe(false);
  });

  it('Validated? stays on when switched on in the edit dialog', async ()=>{
    await getEditView(schemaObj, ()=>Promise.resolve({
      oid: 1234, name: 'fk', conenforced: true, convalidated: false, columns: [],
    }));
    const user = userEvent.setup();
    await user.click(screen.getByRole('tab', {name: 'Definition'}));

    // The switch has no accessible name, so find it through its label.
    const getSwitch = ()=>document.getElementById(
      screen.getByText('Validated?').closest('label').htmlFor
    );
    expect(getSwitch().checked).toBe(false);
    await user.click(getSwitch());
    expect(getSwitch().checked).toBe(true);
  });

  it('validating a foreign key in the table dialog is not undone', ()=>{
    let field = _.find(schemaObj.fields, (f)=>f.id=='convalidated');
    schemaObj.top = new TableSchema({}, null);
    schemaObj.top.state = {initData: {
      foreign_key: [{cid: 'c1', oid: 1234, conenforced: true, convalidated: false}],
    }};
    let state = {cid: 'c1', oid: 1234, conenforced: true, convalidated: true};

    // Validated? itself changed: leave it alone.
    expect(field.depChange(state, ['foreign_key', 0, 'convalidated'])).toBeUndefined();
    // Enforced? changed: restore the original validation.
    expect(field.depChange({...state, convalidated: true}, ['foreign_key', 0, 'conenforced']))
      .toEqual({convalidated: false});
  });

  it('enforcing a foreign key that was not enforced validates it', ()=>{
    let field = _.find(schemaObj.fields, (f)=>f.id=='convalidated');

    schemaObj.state = {initData: {oid: 1234, conenforced: false, convalidated: false}};
    expect(field.depChange({oid: 1234, conenforced: true, convalidated: false}, ['conenforced']))
      .toEqual({convalidated: true});
    expect(field.readonly({oid: 1234, conenforced: true})).toBe(true);
  });

  it('a foreign key using PERIOD only allows NO ACTION', ()=>{
    for(const id of ['confupdtype', 'confdeltype']) {
      let field = _.find(schemaObj.fields, (f)=>f.id==id);
      expect(field.depChange({conperiod: true})).toEqual({[id]: 'a'});
      expect(field.depChange({conperiod: false})).toBeUndefined();
      expect(field.readonly({conperiod: true})).toBe(true);
      expect(field.readonly({conperiod: false})).toBeFalsy();
    }
  });

  it('table column addition is a no-op for a removed foreign key', ()=>{
    schemaObj.top = new TableSchema({}, null);
    expect(getFieldDepChange(schemaObj, 'columns')(undefined, ['columns'], null, {
      type: SCHEMA_STATE_ACTIONS.ADD_ROW,
      path: ['columns'],
    })).toBeUndefined();
    expect(schemaObj.fkHeaderSchema.state).toBeNull();
  });

  it('columns formatter', ()=>{
    let formatter = _.find(schemaObj.fields, (f)=>f.id=='columns').cell().controlProps.formatter;
    expect(formatter.fromRaw([{
      local_column: 'lid',
      referenced: 'rid',
    }])).toBe('(lid) -> (rid)');

    expect(formatter.fromRaw([])).toBe('');
  });

  it('validate', ()=>{
    let state = {};
    let setError = jest.fn();

    state.columns = ['id'];
    state.autoindex = true;
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('coveringindex', 'Please specify covering index name.');

    state.coveringindex = 'asdas';
    expect(schemaObj.validate(state, setError)).toBe(false);

    state.conperiod = true;
    expect(schemaObj.validate(state, setError)).toBe(true);
    expect(setError).toHaveBeenCalledWith('columns', 'A foreign key using PERIOD needs at least two columns.');

    state.columns = ['id', 'valid_at'];
    expect(schemaObj.validate(state, setError)).toBe(false);
  });
});

