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
import VariableSchema from 'top/browser/server_groups/servers/static/js/variable.ui';
import SecLabelSchema from 'top/browser/server_groups/servers/static/js/sec_label.ui';
import _ from 'lodash';
import { isEmptyString } from '../../../../../../../../../static/js/validators';
import { getNodePrivilegeRoleSchema } from '../../../../../../static/js/privilege.ui';
import { getNodeAjaxOptions } from '../../../../../../../../static/js/node_ajax';

export function getNodeColumnSchema(treeNodeInfo, itemNodeData, pgBrowser) {
  return new ColumnSchema(
    (privileges)=>getNodePrivilegeRoleSchema(this, treeNodeInfo, itemNodeData, privileges),
    treeNodeInfo,
    ()=>getNodeAjaxOptions('get_types', pgBrowser.Nodes['table'], treeNodeInfo, itemNodeData, {
      cacheLevel: 'table',
    }),
    ()=>getNodeAjaxOptions('get_collations', pgBrowser.Nodes['collation'], treeNodeInfo, itemNodeData),
    ()=>getNodeAjaxOptions('get_geometry_types', pgBrowser.Nodes['table'], treeNodeInfo, itemNodeData, {
      cacheLevel: 'table',
    }),
  );
}

export default class ColumnSchema extends BaseUISchema {
  constructor(getPrivilegeRoleSchema, nodeInfo, cltypeOptions, collspcnameOptions, geometryTypes, inErd=false) {
    super({
      name: undefined,
      attowner: undefined,
      atttypid: undefined,
      attnum: undefined,
      cltype: undefined,
      collspcname: undefined,
      attacl: undefined,
      description: undefined,
      parent_tbl: undefined,
      min_val_attlen: undefined,
      min_val_attprecision: undefined,
      max_val_attlen: undefined,
      max_val_attprecision: undefined,
      edit_types: undefined,
      is_primary_key: false,
      inheritedfrom: undefined,
      attstattarget:undefined,
      attnotnull: false,
      notnull_notvalid: false,
      notnull_noinherit: false,
      attlen: null,
      attprecision: null,
      attidentity: 'a',
      attoptions: [],
      seqincrement: undefined,
      seqstart: undefined,
      seqmin: undefined,
      seqmax: undefined,
      seqcache: undefined,
      seqcycle: undefined,
      colconstype: 'n',
      genexpr: undefined,
      attgenerated: undefined,
      srid: null,
      geometry: null,
    });

    this.getPrivilegeRoleSchema = getPrivilegeRoleSchema;
    this.nodeInfo = nodeInfo;
    this.cltypeOptions = cltypeOptions;
    this.collspcnameOptions = collspcnameOptions;
    this.geometryTypes = geometryTypes;
    this.inErd = inErd;

    this.datatypes = [];
  }

  get idAttribute() {
    return 'attnum';
  }

  inSchemaWithColumnCheck(state) {
    // disable all fields if column is listed under view or mview
    if (this.nodeInfo && (('view' in this.nodeInfo && this.nodeInfo?.server?.version < 130000) || 'mview' in this.nodeInfo)) {
      return true;
    }

    if(this.nodeInfo &&  ('schema' in this.nodeInfo)) {
      // inheritedfrom/inheritedfromtable check is useful when we use this
      // schema in table node. A column inherited from a parent table should
      // always be read-only, whether it was already present when the table
      // was opened (inheritedfromtable, set on the properties fetch) or was
      // just added interactively via 'Inherited from table(s)'
      // (inheritedfrom, set on the freshly fetched column). This must be
      // checked before the isNew() check below, as interactively added
      // inherited columns don't carry an attnum yet and would otherwise be
      // (wrongly) treated as new, editable rows.
      if (this.isInheritedColumn(state)) {
        return true;
      }

      if(this.isNew(state)) {
        return false;
      }

      // ie: it's position is less than 1
      return !(!_.isUndefined(state.attnum) && state.attnum > 0);
    }
    return false;
  }

  editableCheckForTable(state) {
    return !this.inSchemaWithColumnCheck(state);
  }

  // Check whether the column is identity column or not
  isIdentityColumn(state) {
    let isIdentity = state.attidentity;
    return !(!_.isUndefined(isIdentity) && !_.isNull(isIdentity) && !_.isEmpty(isIdentity));
  }

  // Check whether the column is a identity column
  isTypeIdentity(state) {
    let colconstype = state.colconstype;
    return (!_.isUndefined(colconstype) && !_.isNull(colconstype) && colconstype == 'i');
  }

  // Check whether the column is a generated column
  isTypeGenerated(state) {
    let colconstype = state.colconstype;
    return (!_.isUndefined(colconstype) && !_.isNull(colconstype) && colconstype == 'g');
  }

  // We will check if we are under schema node & in 'create' mode
  inSchemaWithModelCheck(state) {
    if(this.nodeInfo && 'schema' in this.nodeInfo)
    {
      // We will disable control if it's in 'edit' mode
      return !(this.isNew(state));
    }
    return true;
  }

  attlenRange(state) {
    for(let o of this.datatypes) {
      if ( state.cltype == o.value ) {
        if(o.length) return {min: o.min_val || 0, max: o.max_val};
      }
    }
    return null;
  }

  attprecisionRange(state) {
    for(let o of this.datatypes) {
      if ( state.cltype == o.value ) {
        // PostgreSQL allows negative precision
        if(o.precision) return {min: -o.max_val, max: o.max_val};
      }
    }
    return null;
  }

  attCell(state) {
    return { cell: this.attlenRange(state) ? 'int' : '' };
  }

  isInheritedFromType(state) {
    return !isEmptyString(state.inheritedfromtype);
  }

  // A column inherited from a parent table should be treated as read-only,
  // whether it was already present when the table was opened
  // (inheritedfromtable, set on the properties fetch) or was just added
  // interactively via 'Inherited from table(s)' (inheritedfrom, set on the
  // freshly fetched column). Shared by any editable/disabled check that
  // needs to special-case inherited columns.
  isInheritedColumn(state) {
    return !isEmptyString(state.inheritedfrom) ||
      !isEmptyString(state.inheritedfromtable);
  }

  // Shared by the inline grid-cell 'Data type' editor and the expanded
  // Definition tab's 'Data type' dropdown, so both apply the exact same
  // edit_types restriction for the same column. isRowNew must be computed
  // by the caller against the *row's* own state (not the enclosing table's
  // or the field's own scalar state), since new columns can be set to any
  // type whilst existing ones may only be altered to one of edit_types.
  editTypesFilter(edit_types, isRowNew) {
    return (options)=>{
      if (isRowNew || this.inErd) {
        return options;
      }
      let allowed = edit_types || [];
      return _.filter(options, (o)=>allowed.indexOf(o.value) > -1);
    };
  }

  // A NOT VALID NOT NULL constraint (PostgreSQL 18+) is offered for a column
  // of an existing table, whether the column is new or not. A new table is
  // empty, so there is nothing to gain from skipping validation there.
  canNotNullBeNotValid() {
    if (this.inErd || !(this.getServerVersion() >= 180000)) {
      return false;
    }
    if (this.top?.isNew()) {
      return false;
    }
    return Boolean(this.nodeInfo && 'table' in this.nodeInfo);
  }

  // Whether a NOT NULL constraint can be made NO INHERIT (PostgreSQL 18+):
  // a column of a table, new or not, but not a partitioned table, which
  // PostgreSQL does not allow it on. Only the table dialog wraps this
  // schema, so a top means a table even when it is new.
  canNotNullBeNoInherit() {
    if (this.inErd || !(this.getServerVersion() >= 180000)) {
      return false;
    }
    if (this.top) {
      return !this.top.sessData?.is_partitioned;
    }
    if (!this.nodeInfo || !('table' in this.nodeInfo)) {
      return false;
    }
    let rel = this.nodeInfo.partition || this.nodeInfo.table;
    return !rel?.is_partitioned;
  }

  // PostgreSQL rejects NOT NULL NO INHERIT when a SERIAL, identity or
  // primary key column is created, although an existing column's
  // constraint can be made NO INHERIT.
  isNoInheritInlineRejected(state) {
    return state.colconstype == 'i' || Boolean(state.is_primary_key) ||
      ['serial', 'bigserial', 'smallserial'].indexOf(state.cltype) > -1;
  }

  // The column as it was loaded, whether this is the column dialog or a row
  // of the table dialog's column grid.
  getOrigData(state) {
    if (this.top) {
      return _.find(
        this.top.origData['columns'], (r) => r.cid == state.cid
      ) || {};
    }
    return this.origData || {};
  }

  get baseFields() {
    let obj = this;

    return [{
      id: 'name', label: gettext('Name'), cell: 'text',
      type: 'text', readonly: obj.inSchemaWithColumnCheck,
      editable: this.editableCheckForTable, noEmpty: true,
      width: 115, controlProps: { trimOnBlur: true },
    },{
      // Need to show this field only when creating new table
      // [in SubNode control]
      id: 'is_primary_key', label: gettext('Primary key?'),
      cell: 'switch', type: 'switch',  width: 100, enableResizing: false, deps:['name', ['primary_key']],
      visible: ()=>{
        return obj.top?.nodeInfo && _.isUndefined(
          obj.top.nodeInfo['table'] || obj.top.nodeInfo['view'] ||
          obj.top?.nodeInfo['mview']
        );
      },
      readonly: (state)=>{
        // Disable it, when one of this:
        // - Primary key already exist
        // - Table is a partitioned table
        if (
          obj.top && ((
            !_.isUndefined(obj.top.sessData['oid'])
              && !_.isUndefined(obj.top.sessData['primary_key'])
              && obj.top.sessData['primary_key'].length > 0
              && !_.isUndefined(obj.top.sessData['primary_key'][0]['oid'])
          ) || (
            'is_partitioned' in obj.top.sessData
            && obj.top.sessData['is_partitioned']
            && obj.getServerVersion() < 11000
          ))
        ) {
          return true;
        }

        let name = state.name;

        return (!obj.inSchemaWithColumnCheck(state)
          && (_.isUndefined(name)  || _.isNull(name) || name == ''));
      },
      editable: function(state) {
        // If primary key already exist then disable.
        if (
          obj.top && (
            !_.isUndefined(obj.top.sessData['oid'])
              && !_.isUndefined(obj.top.sessData['primary_key'])
              && obj.top.sessData['primary_key'].length > 0
              && !_.isUndefined(obj.top.sessData['primary_key'][0]['oid'])
          )
        ) {
          return false;
        }

        // If table is partitioned table then disable
        if(
          obj.top && (
            'is_partitioned' in obj.top.sessData
          && obj.top.sessData['is_partitioned']
          && obj.getServerVersion() < 11000)
        ) {
          return false;
        }

        return !obj.inSchemaWithColumnCheck(state);
      },
    },{
      id: 'attnum', label: gettext('Position'), cell: 'text',
      type: 'text', disabled: this.inCatalog, mode: ['properties'],
    },{
      id: 'cltype', label: gettext('Data type'),
      readonly: obj.inSchemaWithColumnCheck, width: 150,
      group: gettext('Definition'), noEmpty: true,
      editable: this.editableCheckForTable,
      options: this.cltypeOptions, optionsLoaded: (options)=>{obj.datatypes = options;},
      // 'edit_types'/'attnum' are declared as deps purely so that the
      // schema view resolves them against this row (not the whole table),
      // and passes them through as the 2nd (depVals) argument below. This
      // is what lets the expanded Definition tab's dropdown apply the same
      // edit_types restriction as the inline grid-cell editor, whose
      // 'cell' callback already receives the full row.
      deps: ['edit_types', 'attnum'],
      type: (state, depVals)=>{
        let [edit_types, attnum] = depVals || [];
        return {
          type: 'select',
          options: this.cltypeOptions,
          controlProps: {
            allowClear: false,
            filter: obj.editTypesFilter(edit_types, obj.isNew({attnum})),
          }
        };
      },
      cell: (row)=>{
        return {
          cell: 'select',
          options: this.cltypeOptions,
          controlProps: {
            allowClear: false,
            filter: obj.editTypesFilter(row?.edit_types, obj.isNew(row)),
          }
        };
      }
    },{
      /* This field is required to send it to back end */
      id: 'inheritedid', label: gettext(''), type: 'text', visible: false,
    },{
      // Need to show this field only when creating new table [in SubNode control]
      id: 'inheritedfrom', label: gettext('Inherited from table'),
      type: 'text', readonly: true, editable: false,
      visible: function() {
        if(this.nodeInfo) {
          return _.isUndefined(this.nodeInfo['table'] || this.nodeInfo['view'] || this.nodeInfo['mview']);
        }
        return false;
      },
    },{
      /* This field is used to track inheritance from composite types */
      id: 'inheritedfromtype',
      label: gettext('Inherited from type'),
      type: 'text',
      visible: false,
    },{
      /* This field is used to track inheritance from parent tables */
      id: 'inheritedfromtable',
      label: gettext('Inherited from table'),
      type: 'text',
      visible: false,
    },{
      /* Store original DEFAULT from composite type to detect modifications */
      id: 'original_defval',
      label: gettext('Original Default'),
      type: 'text',
      visible: false,
    },{
      /* Store original NOT NULL from composite type to detect modifications */
      id: 'original_attnotnull',
      label: gettext('Original NOT NULL'),
      type: 'boolean',
      visible: false,
    },{
      id:'geometry', label: gettext('Geometry Type'), deps: ['cltype'],
      group: gettext('Definition'), type: 'select', options: this.geometryTypes,
      disabled: (state) => {
        return !(state.cltype == 'geometry' || state.cltype == 'geography');
      },
      depChange: (state) => {
        let cltype = state.cltype;
        if (cltype != 'geometry' && cltype != 'geography') {
          return {
            ...state,
            geometry: null
          };
        }
      },
      visible: (state) => {
        return (state.cltype == 'geometry' || state.cltype == 'geography');
      }
    },{
      id:'srid', label: gettext('SRID'), deps: ['cltype'],
      group: gettext('Definition'), type: 'int',
      depChange: (state) => {
        let cltype = state.cltype;
        if (cltype != 'geometry' && cltype != 'geography') {
          return {
            ...state,
            srid: null
          };
        }
      },
      disabled: function(state) {
        return !(state.cltype == 'geometry' || state.cltype == 'geography');
      },
      visible: function(state) {
        return (state.cltype == 'geometry' || state.cltype == 'geography');
      }
    },{
      id: 'attlen', label: gettext('Length/Precision'),
      deps: ['cltype'], type: 'int', group: gettext('Definition'), width: 120, enableResizing: false,
      cell: (state)=>{
        return obj.attCell(state);
      },
      depChange: (state)=>{
        let range = this.attlenRange(state);
        if(range) {
          return {
            ...state, min_val_attlen: range.min, max_val_attlen: range.max,
          };
        } else {
          return {
            ...state, attlen: null,
          };
        }
      },
      disabled: function(state) {
        return !obj.attlenRange(state);
      },
      editable: function(state) {
        // A column inherited from a parent table should stay read-only.
        if (obj.isInheritedColumn(state)) {
          return false;
        }
        return Boolean(obj.attlenRange(state));
      },
    },{
      id: 'min_val_attlen', skipChange: true, visible: false, type: '',
    },{
      id: 'max_val_attlen', skipChange: true, visible: false, type: '',
    },{
      id: 'attprecision', label: gettext('Scale'), width: 60, enableResizing: false,
      deps: ['cltype'], type: 'int', group: gettext('Definition'),
      cell: (state)=>{
        return obj.attCell(state);
      },
      depChange: (state)=>{
        let range = this.attprecisionRange(state);
        if(range) {
          return {
            ...state, min_val_attprecision: range.min, max_val_attprecision: range.max,
          };
        } else {
          return {
            ...state, attprecision: null,
          };
        }
      },
      disabled: function(state) {
        return !this.attprecisionRange(state);
      },
      editable: function(state) {
        // A column inherited from a parent table should stay read-only.
        if (obj.isInheritedColumn(state)) {
          return false;
        }
        return Boolean(obj.attprecisionRange(state));
      },
    },{
      id: 'min_val_attprecision', skipChange: true, visible: false, type: '',
    },{
      id: 'max_val_attprecision', skipChange: true, visible: false, type: '',
    },{
      id: 'attcompression', label: gettext('Compression'),
      group: gettext('Definition'), type: 'select', deps: ['cltype'],
      controlProps: { placeholder: gettext('Select compression'), allowClear: false},
      options: [
        {label: 'PGLZ', value: 'pglz'},
        {label: 'LZ4', value: 'lz4'}
      ],
      disabled: function(state) {
        return !obj.attlenRange(state);
      },
      depChange: (state)=>{
        if(!obj.attlenRange(state)) {
          return { attcompression: '' };
        }
      },
      min_version: 140000,
    }, {
      id: 'collspcname', label: gettext('Collation'), cell: 'select',
      type: 'select', group: gettext('Definition'),
      deps: ['cltype'], options: this.collspcnameOptions,
      disabled: (state)=>{
        for(let o of this.datatypes) {
          if ( state.cltype == o.value ) {
            if(o.is_collatable) return false;
          }
        }
        return true;
      }, depChange: (state)=>{
        for(let o of this.datatypes) {
          if ( state.cltype == o.value ) {
            if(o.is_collatable) return {};
          }
        }
        return {collspcname: null};
      }
    },{
      id: 'attstattarget', label: gettext('Statistics'), cell: 'text',
      type: 'text', readonly: obj.inSchemaWithColumnCheck, mode: ['properties', 'edit'],
      group: gettext('Definition'),
    },{
      id: 'attstorage', label: gettext('Storage'), group: gettext('Definition'),
      type: 'select', mode: ['properties', 'edit', 'create'],
      cell: 'select', readonly: obj.inSchemaWithColumnCheck,
      controlProps: { placeholder: gettext('Select storage'),
        allowClear: false,
      },
      options: function() {
        let options = [{
          label: gettext('PLAIN'), value: 'p'
        },{
          label: gettext('MAIN'), value: 'm'
        },{
          label: gettext('EXTERNAL'), value: 'e'
        },{
          label: gettext('EXTENDED'), value: 'x'
        }];

        if (obj.getServerVersion() >= 160000) {
          options.push({
            label: gettext('DEFAULT'), value: 'd',
          });
        }
        return options;
      },
      visible: (state) => {
        if (obj.getServerVersion() >= 160000) {
          return true;
        } else if (obj.isNew(state)) {
          return false;
        } else {
          return true;
        }
      },
    },{
      id: 'defval', label: gettext('Default'), cell: 'text',
      type: 'text', group: gettext('Constraints'), deps: ['cltype', 'colconstype'],
      readonly: obj.inSchemaWithColumnCheck,
      disabled: function(state) {
        let isDisabled = ['serial', 'bigserial', 'smallserial'].indexOf(state.cltype) > -1;
        isDisabled = isDisabled || state.colconstype != 'n';
        if(!isDisabled && this.isInheritedFromType(state)) {
          return isDisabled = false;
        }
        return isDisabled;
      }, depChange: (state)=>{
        let isDisabled = false;
        if(!obj.inSchemaWithModelCheck(state)) {
          isDisabled = ['serial', 'bigserial', 'smallserial'].indexOf(state.cltype) > -1;
        }
        isDisabled = isDisabled || state.colconstype != 'n';
        // Allow editing for OF TYPE columns, but block for table inheritance
        if (isDisabled && obj.isNew(state) && !this.isInheritedFromType(state)) {
          return {defval: undefined};
        }
      }, editable: function(state) {
        // Allow editing for OF TYPE columns (inheritedfromtype)
        // But block editing for parent table inheritance (inheritedfromtable or inheritedfrom without inheritedfromtype)
        if (this.isInheritedFromType(state)) {
          return true;
        }
        // inheritedfrom has value then we should disable it
        return this.editableCheckForTable(state);
      },
    },{
      id: 'attnotnull', label: gettext('Not NULL?'), cell: 'switch',
      type: 'switch', width: 80, enableResizing: false,
      group: gettext('Constraints'), editable: this.editableCheckForTable,
      deps: ['colconstype'],
      readonly: (state) => {
        return obj.inSchemaWithColumnCheck(state);
      }, depChange:(state)=>{
        if (state.colconstype == 'i') {
          return {attnotnull: true};
        }
      }
    },{
      id: 'notnull_notvalid', label: gettext('Don\'t validate?'),
      type: 'switch', group: gettext('Constraints'),
      mode: ['properties', 'create', 'edit'], min_version: 180000,
      deps: ['attnotnull', 'colconstype'],
      visible: () => obj.canNotNullBeNotValid(),
      depChange: (state) => {
        if (!state.attnotnull || state.colconstype == 'i') {
          return {notnull_notvalid: false};
        }
      },
      readonly: (state) => {
        if (obj.inSchemaWithColumnCheck(state) || !state.attnotnull
          || state.colconstype == 'i') {
          return true;
        }
        if (obj.isNew(state)) {
          return false;
        }
        // A validated NOT NULL constraint cannot be made NOT VALID, but a
        // NOT VALID one can be validated, and one can be added. One that
        // is only inherited from a parent has no local name, and is
        // validated on the parent.
        let origData = obj.getOrigData(state);
        return Boolean(origData.attnotnull) && !(origData.notnull_notvalid
          && origData.notnull_notvalid_conname);
      },
    },{
      id: 'notnull_noinherit', label: gettext('No inherit?'),
      type: 'switch', group: gettext('Constraints'),
      mode: ['properties', 'create', 'edit'], min_version: 180000,
      deps: ['attnotnull', 'colconstype', 'cltype', 'is_primary_key'],
      visible: () => obj.canNotNullBeNoInherit(),
      depChange: (state) => {
        if (!state.attnotnull || (obj.isNew(state) &&
          obj.isNoInheritInlineRejected(state))) {
          return {notnull_noinherit: false};
        }
      },
      readonly: (state) => {
        if (obj.inSchemaWithColumnCheck(state) || !state.attnotnull) {
          return true;
        }
        if (obj.isNew(state)) {
          return obj.isNoInheritInlineRejected(state);
        }
        // A NOT NULL constraint inherited from a parent table cannot be
        // altered.
        return Boolean(obj.getOrigData(state).notnull_inherited);
      },
    }, {
      id: 'colconstype',
      label: gettext('Type'),
      cell: 'text',
      group: gettext('Constraints'),
      type: (state)=>{
        let options = [
          {'label': gettext('NONE'), 'value': 'n'},
          {'label': gettext('IDENTITY'), 'value': 'i'},
        ];

        if (this.getServerVersion() >= 120000) {
          // You can't change the existing column to Generated column.
          if (this.isNew(state)) {
            options.push({
              'label': gettext('GENERATED'),
              'value': 'g',
            });
          } else {
            options.push({
              'label': gettext('GENERATED'),
              'value': 'g',
              'disabled': true,
            });
          }
        }

        return {
          type: 'toggle',
          options: options,
        };
      },
      disabled: function(state) {
        return (!this.isNew(state) && state.colconstype == 'g');
      }, min_version: 100000,
    }, {
      id: 'attidentity', label: gettext('Identity'),
      cell: 'select', type: 'select',
      controlProps: {placeholder: gettext('Select identity'), allowClear: false},
      min_version: 100000, group: gettext('Constraints'),
      options: [
        {label: gettext('ALWAYS'), value: 'a'},
        {label: gettext('BY DEFAULT'), value: 'd'},
      ],
      deps: ['colconstype'],
      visible: this.isTypeIdentity,
      disabled: false,
    },{
      id: 'seqincrement', label: gettext('Increment'), type: 'int',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      min: 1, deps: ['attidentity', 'colconstype'], disabled: this.isIdentityColumn,
      visible: this.isTypeIdentity,
    },{
      id: 'seqstart', label: gettext('Start'), type: 'int',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      disabled: this.isIdentityColumn, deps: ['attidentity', 'colconstype'],
      visible: this.isTypeIdentity,
    },{
      id: 'seqmin', label: gettext('Minimum'), type: 'int',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      deps: ['attidentity', 'colconstype'], disabled: this.isIdentityColumn,
      visible: this.isTypeIdentity,
    },{
      id: 'seqmax', label: gettext('Maximum'), type: 'int',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      deps: ['attidentity', 'colconstype'], disabled: this.isIdentityColumn,
      visible: this.isTypeIdentity,
    },{
      id: 'seqcache', label: gettext('Cache'), type: 'int',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      min: 1, deps: ['attidentity', 'colconstype'], disabled: this.isIdentityColumn,
      visible: this.isTypeIdentity,
    },{
      id: 'seqcycle', label: gettext('Cycled'), type: 'switch',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      deps: ['attidentity', 'colconstype'], disabled: this.isIdentityColumn,
      visible: this.isTypeIdentity,
    },{
      id: 'genexpr', label: gettext('Expression'), type: 'text',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      min_version: 120000, deps: ['colconstype'], visible: this.isTypeGenerated,
      readonly: function(state) {
        return !this.isNew(state);
      },
    },{
      // PostgreSQL 18 added virtual generated columns, computed when read
      // rather than stored, and made VIRTUAL the default. Follow that for a
      // new generated column, but use STORED, the only kind older versions
      // support, below 18. An existing column shows the kind it has.
      id: 'attgenerated', label: gettext('Kind'), type: 'select',
      mode: ['properties', 'create', 'edit'], group: gettext('Constraints'),
      controlProps: {allowClear: false},
      options: [
        {label: gettext('STORED'), value: 's'},
        {label: gettext('VIRTUAL'), value: 'v'},
      ],
      min_version: 180000, deps: ['colconstype'], visible: this.isTypeGenerated,
      readonly: function(state) {
        return !this.isNew(state);
      },
      depChange: (state)=>{
        if (obj.isNew(state) && state.colconstype == 'g' && !state.attgenerated) {
          return {attgenerated: obj.getServerVersion() >= 180000 ? 'v' : 's'};
        }
      },
    },{
      id: 'is_pk', label: gettext('Primary key?'),
      type: 'switch', mode: ['properties'],
      group: gettext('Definition'),
    },{
      id: 'is_fk', label: gettext('Foreign key?'),
      type: 'switch', mode: ['properties'],
      group: gettext('Definition'),
    },{
      id: 'is_inherited', label: gettext('Inherited?'),
      type: 'switch', mode: ['properties'],
      group: gettext('Definition'),
    },{
      id: 'tbls_inherited', label: gettext('Inherited from table(s)'),
      type: 'text', mode: ['properties'], deps: ['is_inherited'],
      group: gettext('Definition'),
      visible: function(state) {
        return !_.isUndefined(state.is_inherited) && state.is_inherited;
      },
    },{
      id: 'is_sys_column', label: gettext('System column?'), cell: 'text',
      type: 'switch', mode: ['properties'],
    },{
      id: 'description', label: gettext('Comment'), cell: 'text',
      type: 'multiline', mode: ['properties', 'create', 'edit'],
      disabled: this.inCatalog,
    },{
      id: 'attoptions', label: gettext('Variables'), type: 'collection',
      group: gettext('Variables'),
      schema: new VariableSchema([
        {label: 'n_distinct', value: 'n_distinct', vartype: 'string'},
        {label: 'n_distinct_inherited', value: 'n_distinct_inherited', vartype: 'string'}
      ], null, null, ['name', 'value']),
      uniqueCol : ['name'], mode: ['edit', 'create'],
      canAdd: true, canEdit: false, canDelete: true,
    },{
      id: 'security', label: gettext('Security'), type: 'group',
      visible: !this.inErd,
    },{
      id: 'attacl', label: gettext('Privileges'), type: 'collection',
      group: 'security',
      schema: this.getPrivilegeRoleSchema(['a','r','w','x']),
      mode: ['edit'], canAdd: true, canDelete: true,
      uniqueCol : ['grantee'],
    },{
      id: 'seclabels', label: gettext('Security labels'), canAdd: true,
      schema: new SecLabelSchema(), group: 'security',
      mode: ['edit', 'create'], editable: false, type: 'collection',
      min_version: 90100, canEdit: false, canDelete: true,
      uniqueCol : ['provider'],
    }];
  }

  validate(state, setError) {
    let msg;

    if (!_.isUndefined(state.cltype) && !isEmptyString(state.attlen)) {
      // Validation for Length field
      if (state.attlen < state.min_val_attlen)
        msg = gettext('Length/Precision should not be less than: ') + state.min_val_attlen;
      if (state.attlen > state.max_val_attlen)
        msg = gettext('Length/Precision should not be greater than: ') + state.max_val_attlen;
      // If we have any error set then throw it to user
      if(msg) {
        setError('attlen', msg);
        return true;
      }
    }

    if (!_.isUndefined(state.cltype) && !isEmptyString(state.attprecision)) {
      // Validation for precision field
      if (state.attprecision < state.min_val_attprecision)
        msg = gettext('Scale should not be less than: ') + state.min_val_attprecision;
      if (state.attprecision > state.max_val_attprecision)
        msg = gettext('Scale should not be greater than: ') + state.max_val_attprecision;
      // If we have any error set then throw it to user
      if(msg) {
        setError('attprecision', msg);
        return true;
      }
    }

    if (state.colconstype == 'g' && isEmptyString(state.genexpr)) {
      msg = gettext('Expression value cannot be empty.');
      setError('genexpr', msg);
      return true;
    }

    if (!this.isNew(state) && state.colconstype == 'i'
      && (this.origData.attidentity == 'a' || this.origData.attidentity == 'd')
        && (state.attidentity == 'a' || state.attidentity == 'd')) {
      if(isEmptyString(state.seqincrement)) {
        msg = gettext('Increment value cannot be empty.');
        setError('seqincrement', msg);
        return true;
      }

      if(isEmptyString(state.seqmin)) {
        msg = gettext('Minimum value cannot be empty.');
        setError('seqmin', msg);
        return true;
      }

      if(isEmptyString(state.seqmax)) {
        msg = gettext('Maximum value cannot be empty.');
        setError('seqmax', msg);
        return true;
      }

      if(isEmptyString(state.seqcache)) {
        msg = gettext('Cache value cannot be empty.');
        setError('seqcache', msg);
        return true;
      }
    }

    if (isEmptyString(state.seqmin) || isEmptyString(state.seqmax))
      return false;

    if ((state.seqmin == 0 && state.seqmax == 0) ||
        (parseInt(state.seqmin, 10) >= parseInt(state.seqmax, 10))) {
      setError('seqmin', gettext('Minimum value must be less than maximum value.'));
      return true;
    }

    if (state.seqstart && state.seqmin && parseInt(state.seqstart) < parseInt(state.seqmin)) {
      setError('seqstart', gettext('Start value cannot be less than minimum value.'));
      return true;
    }

    if (state.seqstart && state.seqmax && parseInt(state.seqstart) > parseInt(state.seqmax)) {
      setError('seqstart', gettext('Start value cannot be greater than maximum value.'));
      return true;
    }

    return false;
  }
}
