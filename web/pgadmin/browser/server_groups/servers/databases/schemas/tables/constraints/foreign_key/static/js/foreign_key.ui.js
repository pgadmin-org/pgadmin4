/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import gettext from 'sources/gettext';
import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import _ from 'lodash';
import { isEmptyString } from 'sources/validators';
import { SCHEMA_STATE_ACTIONS } from 'sources/SchemaView';
import { DataGridFormHeader } from 'sources/SchemaView/DataGridView';
import { getNodeAjaxOptions, getNodeListByName } from '../../../../../../../../../static/js/node_ajax';
import TableSchema from '../../../../static/js/table.ui';


export function getNodeForeignKeySchema(treeNodeInfo, itemNodeData, pgBrowser, noColumns=false, initData={}) {
  return new ForeignKeySchema({
    local_column: noColumns ? [] : ()=>getNodeListByName('column', treeNodeInfo, itemNodeData),
    references: ()=>getNodeAjaxOptions('all_tables', pgBrowser.Nodes['table'], treeNodeInfo, itemNodeData, {cacheLevel: 'server'}, (rows)=>{
      return rows.map((r)=>({
        'value': r.value,
        'image': 'icon-table',
        'label': r.label,
        oid: r.oid,
      }));
    }),
  },
  treeNodeInfo,
  (params)=>{
    return getNodeAjaxOptions('get_columns', pgBrowser.Nodes['table'], treeNodeInfo, itemNodeData, {urlParams: params, useCache:false}, (rows)=>{
      return rows.map((r)=>({
        'value': r.name,
        'image': 'icon-column',
        'label': r.name,
      }));
    });
  }, initData);
}

class ForeignKeyHeaderSchema extends BaseUISchema {
  constructor(fieldOptions, getColumns) {
    super({
      local_column: undefined,
      references: undefined,
      referenced: undefined,
      _disable_references: false,
      columns_updated_at: 0,
    });

    this.fieldOptions = fieldOptions;
    this.getColumns = getColumns;
  }

  changeColumnOptions(columns) {
    this.fieldOptions.local_column = columns;
    if (this.state)
      this.state.data = {...this.state.data, columns_updated_at: Date.now()};
  }

  addDisabled(state) {
    return !(
      state.local_column && (
        state.references || this.origData.references
      ) && state.referenced
    );
  }

  /* Data to ForeignKeyColumnSchema will added using the header form */
  getNewData(data) {
    let references_table_name = _.find(
      this.refTables,
      (t) => t.value == data.references || t.value == this.origData.references
    )?.label;

    return {
      local_column: data.local_column,
      referenced: data.referenced,
      references: data.references,
      references_table_name: references_table_name,
    };
  }

  get baseFields() {
    let obj = this;
    return [{
      id: 'local_column', label: gettext('Local column'), editable: false,
      deps: ['columns_updated_at'],
      type: () => ({
        type: 'select',
        options: this.fieldOptions.local_column,
        optionsReloadBasis: this.fieldOptions.local_column?.map ?
          _.join(this.fieldOptions.local_column.map((c) => c.label), ',') :
          null
      }),
    },{
      id: 'references', label: gettext('References'), type: 'select', editable: false,
      options: this.fieldOptions.references,
      optionsReloadBasis: this.fieldOptions.references?.map ? _.join(this.fieldOptions.references.map((c)=>c.label), ',') : null,
      optionsLoaded: (rows)=>obj.refTables=rows,
      disabled: (state) => {
        return state._disable_references;
      }
    },{
      id: 'referenced', label: gettext('Referencing'), editable: false,
      deps: ['references'],
      type: (state)=>{
        return {
          type: 'select',
          options: state.references ? ()=>this.getColumns({tid: state.references}) : [],
          optionsReloadBasis: state.references,
        };
      },
    },
    {
      id: '_disable_references', label: '', type: 'switch', visible: false
    }];
  }
}

export class ForeignKeyColumnSchema extends BaseUISchema {
  constructor() {
    super({
      local_column: undefined,
      referenced: undefined,
      references: undefined,
      references_table_name: undefined,
    });
  }

  get baseFields() {
    return [{
      id: 'local_column', label: gettext('Local'), type:'text', editable: false,
      cell:'',
    },{
      id: 'referenced', label: gettext('Referenced'), type: 'text', editable: false,
      cell:'',
    },{
      id: 'references_table_name', label: gettext('Referenced Table'), type: 'text', editable: false,
      cell:'',
    }];
  }
}

export default class ForeignKeySchema extends BaseUISchema {
  constructor(fieldOptions={}, nodeInfo={}, getColumns=()=>[], initValues={}, inErd=false) {
    super({
      name: undefined,
      reftab: undefined,
      oid: undefined,
      is_sys_obj: undefined,
      comment: undefined,
      condeferrable: undefined,
      condeferred: undefined,
      confmatchtype: false,
      convalidated: undefined,
      conenforced: true,
      conperiod: false,
      columns: undefined,
      confupdtype: 'a',
      confdeltype: 'a',
      confdelsetcols: [],
      autoindex: true,
      coveringindex: undefined,
      hasindex:undefined,
      ...initValues,
    });

    this.nodeInfo = nodeInfo;

    this.fkHeaderSchema = new ForeignKeyHeaderSchema(fieldOptions, getColumns);
    this.fkHeaderSchema.fkObj = this;
    this.fkColumnSchema = new ForeignKeyColumnSchema();
    this.inErd = inErd;
  }

  get idAttribute() {
    return 'oid';
  }

  get inTable() {
    return this.top && this.top instanceof TableSchema;
  }

  changeColumnOptions(columns) {
    this.fkHeaderSchema.changeColumnOptions(columns);
  }

  isReadonly(state) {
    // If we are in table edit mode then
    if(this.top) {
      return !_.isUndefined(state.oid);
    }
    return !this.isNew(state);
  }

  getOrigData(state) {
    if(this.inTable && this.top) {
      return _.find(
        this.top.origData['foreign_key'],
        (r) => r.cid == state.cid
      ) || {};
    }
    return this.origData || {};
  }

  get baseFields() {
    let obj = this;

    return [{
      id: 'name', label: gettext('Name'), type: 'text', cell: 'text',
      mode: ['properties', 'create', 'edit'], editable:true,
    },{
      id: 'oid', label: gettext('OID'), cell: 'string',
      type: 'text' , mode: ['properties'],
    },{
      id: 'is_sys_obj', label: gettext('System foreign key?'),
      type: 'switch', mode: ['properties'],
    },{
      id: 'comment', label: gettext('Comment'), cell: 'text',
      type: 'multiline', mode: ['properties', 'create', 'edit'],
      deps:['name'], disabled:function(state) {
        return isEmptyString(state.name);
      }, depChange: (state)=>{
        if(isEmptyString(state.name)) {
          return {comment: ''};
        }
      }
    },{
      id: 'condeferrable', label: gettext('Deferrable?'),
      type: 'switch', group: gettext('Definition'),
      readonly: obj.isReadonly,
    },{
      id: 'condeferred', label: gettext('Deferred?'),
      type: 'switch', group: gettext('Definition'),
      deps: ['condeferrable'],
      disabled: function(state) {
        // Disable if condeferred is false or unselected.
        return !state.condeferrable;
      },
      readonly: obj.isReadonly,
      depChange: (state)=>{
        if(!state.condeferrable) {
          return {condeferred: false};
        }
      }
    },{
      id: 'confmatchtype', label: gettext('Match type'),
      type: 'toggle', group: gettext('Definition'),
      options: [
        {label: 'FULL', value: true},
        {label: 'SIMPLE', value: false},
      ], readonly: obj.isReadonly,
    },{
      id: 'conperiod', label: gettext('Period?'),
      type: 'switch', group: gettext('Definition'), min_version: 180000,
      readonly: obj.isReadonly,
      helpMessage: gettext('Make this a temporal foreign key: the last column pair is compared with PERIOD, and the referenced key must use WITHOUT OVERLAPS.'),
      helpMessageMode: ['edit', 'create'],
    },{
      id: 'conenforced', label: gettext('Enforced?'),
      type: 'switch', group: gettext('Definition'), min_version: 180000,
    },{
      id: 'convalidated', label: gettext('Validated?'),
      type: 'switch', group: gettext('Definition'),
      deps: ['conenforced'],
      readonly: (state)=>{
        // A NOT ENFORCED foreign key cannot be validated.
        if(state.conenforced === false) {
          return true;
        }
        if(!obj.isNew(state)) {
          let origData = obj.getOrigData(state);
          // Enforcing an existing foreign key also validates it.
          return origData.convalidated || origData.conenforced === false;
        }
        return false;
      },
      depChange: (state, source)=>{
        if(state.conenforced === false) {
          return {convalidated: false};
        }
        // SchemaView also calls this when Validated? itself changes, and
        // that change must not be reset: only react to Enforced?.
        if(!obj.isNew(state) && _.last(source) === 'conenforced') {
          let origData = obj.getOrigData(state);
          // Switching enforcement back restores the original validation,
          // and enforcing a foreign key that was not enforced validates it.
          return {
            convalidated: origData.conenforced === false ?
              true : origData.convalidated,
          };
        }
      },
    },{
      id: 'autoindex', label: gettext('Auto FK index?'),
      type: 'switch', group: gettext('Definition'),
      deps: ['name', 'hasindex'],
      readonly: (state)=>{
        if(!obj.isNew(state)) {
          return true;
        }
        // If we are in table edit mode then
        return state.hasindex;
      },
      depChange: (state, source, topState, actionObj)=>{
        if(!obj.isNew(state)) {
          return {};
        }
        // If we are in table edit mode
        if(obj.inTable && !this.inErd) {
          if(obj.isNew(state) && obj.top.isNew()) {
            return {autoindex: false, coveringindex: ''};
          }
        }

        let oldindex;
        if(obj.inTable) {
          let oldFk = _.get(actionObj.oldState, _.slice(actionObj.path, 0, -1));
          oldindex = 'fki_'+oldFk.name;
        } else {
          oldindex = 'fki_'+actionObj.oldState.name;
        }
        if(state.hasindex) {
          return {};
        } else if(!state.autoindex) {
          return {coveringindex: ''};
        } else if(state.autoindex && !isEmptyString(state.name) &&
            (isEmptyString(state.coveringindex) || oldindex == state.coveringindex)){
          return {coveringindex: 'fki_'+state.name};
        }
      },
    },{
      id: 'coveringindex', label: gettext('Covering index'), type: 'text',
      mode: ['properties', 'create', 'edit'], group: gettext('Definition'),
      deps:['autoindex', 'hasindex'],
      disabled: (state)=>{
        return !state.autoindex && !state.hasindex;
      },
      readonly: this.isReadonly,
    },{
      id: 'references_table_name', label: gettext('Referenced Table'),
      type: 'text', group: gettext('Columns'), editable: false, visible:false, deps: ['columns'],
      cell: (state)=>({
        cell: '',
        controlProps: {
          formatter: {
            fromRaw: ()=>{
              if(state.columns?.length > 0) {
                return _.join(_.map(state.columns, 'references_table_name'), ',');
              }
              return '';
            }
          }
        }
      }),
    },{
      id: 'columns', label: gettext('Columns'),
      group: gettext('Columns'), type: 'collection',
      mode: ['create', 'edit', 'properties'],
      editable: false, schema: this.fkColumnSchema,
      headerSchema: this.fkHeaderSchema,
      headerFormVisible: (state)=>obj.isNew(state),
      GridHeader: DataGridFormHeader,
      uniqueCol: ['local_column', 'references', 'referenced'],
      canAdd: (state)=>obj.isNew(state),
      canDelete: (state)=>obj.isNew(state),
      readonly: obj.isReadonly,
      cell: () => ({
        cell: '',
        controlProps: {
          formatter: {
            fromRaw: (rawValue)=>{
              let cols = [],
                remoteCols = [];
              if (rawValue?.length > 0) {
                rawValue.forEach((col)=>{
                  cols.push(col.local_column);
                  remoteCols.push(col.referenced);
                });
                return '('+cols.join(', ')+') -> ('+ remoteCols.join(', ')+')';
              }
              return '';
            },
          }
        },
      }),
      deps: ()=>{
        let ret = [];
        if(obj.inTable) {
          ret.push(['columns']);
        }
        return ret;
      },
      depChange: (state, source, topState, actionObj)=>{
        /* If in table, sync up value with columns in table */
        if(obj.inTable && !state) {
          /* the FK is removed by some other dep, this can be a no-op */
          return;
        }
        let currColumns = state.columns || [];
        let setCols = state.confdelsetcols;
        if(obj.inTable && source[0] == 'columns') {
          if(actionObj.type == SCHEMA_STATE_ACTIONS.DELETE_ROW) {
            let column = _.get(actionObj.oldState, actionObj.path.concat(actionObj.value));
            currColumns = _.filter(currColumns, (cc)=>cc.local_column != column.name);
            // A deleted column cannot stay in the ON DELETE column list.
            setCols = _.without(setCols, column.name);
          } else if(actionObj.type == SCHEMA_STATE_ACTIONS.SET_VALUE) {
            let tabColPath = _.slice(actionObj.path, 0, -1);
            let column = _.get(actionObj.oldState, tabColPath);
            let newName = _.get(topState, tabColPath).name;
            let idx = _.findIndex(currColumns, (cc)=>cc.local_column == column.name);
            if(idx > -1) {
              currColumns[idx].local_column = newName;
            }
            // Keep the ON DELETE column list in step with a renamed column.
            setCols = _.map(setCols, (c)=>c === column.name ? newName : c);
          }
        } else if(actionObj.type == SCHEMA_STATE_ACTIONS.ADD_ROW) {
          // Set references value.
          obj.fkHeaderSchema.origData.references = null;
          obj.fkHeaderSchema.origData.references =
            obj.fkHeaderSchema.sessData.references;
          obj.fkHeaderSchema.origData._disable_references = true;
        }
        // The field is read-only on an existing key, but its value must still
        // follow a renamed or deleted column, or it would show up empty.
        if(!_.isEmpty(state.confdelsetcols) &&
          !_.isEqual(setCols, state.confdelsetcols)) {
          return {columns: currColumns, confdelsetcols: setCols};
        }
        return {columns: currColumns};
      },
    },{
      id: 'confupdtype', label: gettext('On update'),
      type:'select', group: gettext('Action'), mode: ['edit','create'],
      deps: ['conperiod'],
      // A foreign key using PERIOD only supports NO ACTION.
      depChange: (state)=>{
        if(state.conperiod) {
          return {confupdtype: 'a'};
        }
      },
      controlProps:{allowClear: false},
      options: [
        {label: 'NO ACTION', value: 'a'},
        {label: 'RESTRICT', value: 'r'},
        {label: 'CASCADE', value: 'c'},
        {label: 'SET NULL', value: 'n'},
        {label: 'SET DEFAULT', value: 'd'},
      ], readonly: (state)=>obj.isReadonly(state) || state.conperiod,
    },{
      id: 'confdeltype', label: gettext('On delete'),
      type:'select', group: gettext('Action'), mode: ['edit','create'],
      deps: ['conperiod'],
      // A foreign key using PERIOD only supports NO ACTION.
      depChange: (state)=>{
        if(state.conperiod) {
          return {confdeltype: 'a'};
        }
      },
      options: [
        {label: 'NO ACTION', value: 'a'},
        {label: 'RESTRICT', value: 'r'},
        {label: 'CASCADE', value: 'c'},
        {label: 'SET NULL', value: 'n'},
        {label: 'SET DEFAULT', value: 'd'},
      ], readonly: (state)=>obj.isReadonly(state) || state.conperiod,
    },{
      // ON DELETE SET NULL / SET DEFAULT can be limited to some of the
      // columns of the key from PostgreSQL 15; an empty list means all.
      id: 'confdelsetcols', label: gettext('On delete columns'),
      group: gettext('Action'), mode: ['edit', 'create'],
      min_version: 150000,
      deps: ['confdeltype', 'columns', 'conperiod'],
      type: (state)=>{
        const cols = _.uniq(_.compact(_.map(state.columns, 'local_column')));
        return {
          type: 'select',
          options: cols.map((col)=>({label: col, value: col})),
          // The select loads its options once; reload them when the columns
          // of the key change.
          optionsReloadBasis: JSON.stringify(cols),
          controlProps: {multiple: true, allowClear: true},
        };
      },
      disabled: (state)=>!['n', 'd'].includes(state.confdeltype),
      readonly: (state)=>obj.isReadonly(state),
      depChange: (state)=>{
        if(!obj.isNew(state) || _.isEmpty(state.confdelsetcols)) {
          return {};
        }
        // The list only applies to SET NULL and SET DEFAULT, and to columns
        // that are still part of this key.
        const keep = ['n', 'd'].includes(state.confdeltype) && !state.conperiod ?
          _.intersection(state.confdelsetcols, _.map(state.columns, 'local_column')) : [];
        if(keep.length != state.confdelsetcols.length) {
          return {confdelsetcols: keep};
        }
        return {};
      },
    }];
  }

  validate(state, setError) {
    if ((_.isUndefined(state.columns) || _.isNull(state.columns) || state.columns.length < 1)) {
      setError('columns', gettext('Please specify columns for Foreign key.'));
      return true;
    }

    if (state.conperiod && state.columns.length < 2) {
      setError('columns', gettext('A foreign key using PERIOD needs at least two columns.'));
      return true;
    }

    if (this.isNew(state)){
      if (state.autoindex && isEmptyString(state.coveringindex)) {
        setError('coveringindex', gettext('Please specify covering index name.'));
        return true;
      }
    }

    return false;
  }
}
