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
export default class CheckConstraintSchema extends BaseUISchema {
  constructor(nodeInfo) {
    super({
      name: undefined,
      oid: undefined,
      description: undefined,
      consrc: undefined,
      connoinherit: undefined,
      convalidated: true,
      conenforced: true,
    });

    this.nodeInfo = nodeInfo;
  }

  get idAttribute() {
    return 'oid';
  }

  get inTable() {
    if(_.isUndefined(this.nodeInfo)) {
      return true;
    }
    return _.isUndefined(this.nodeInfo['check_constraint']);
  }

  isReadonly(state) {
    // If we are in table edit mode then
    if(this.top) {
      return !_.isUndefined(state.oid);
    }
    return !this.isNew(state);
  }

  // PostgreSQL 19 and later can change whether an existing check
  // constraint is enforced.
  canAlterEnforced() {
    let version = this.top?.getServerVersion?.() ?? this.getServerVersion();
    return (version ?? 0) >= 190000;
  }

  getOrigData(state) {
    if(this.inTable && this.top) {
      return _.find(
        this.top.origData['check_constraint'],
        (r) => r.oid == state.oid
      ) || {};
    }
    return this.origData || {};
  }

  get baseFields() {
    let obj = this;

    return [{
      id: 'name', label: gettext('Name'), type:'text', cell:'text',
      mode: ['properties', 'create', 'edit'], editable:true,
    },{
      id: 'oid', label: gettext('OID'), cell: 'text',
      type: 'text' , mode: ['properties'],
    },{
      id: 'is_sys_obj', label: gettext('System check constraint?'),
      cell:'boolean', type: 'switch', mode: ['properties'],
    },{
      id: 'comment', label: gettext('Comment'), type: 'multiline', cell: 'text',
      mode: ['properties', 'create', 'edit'],
      deps:['name'], disabled: function(state) {
        return isEmptyString(state.name);
      },
      depChange: (state)=>{
        if(isEmptyString(state.name)) {
          return {comment: ''};
        }
      },
    },{
      id: 'consrc', label: gettext('Check'), type: 'multiline', cell: 'text',
      group: gettext('Definition'), mode: ['properties', 'create', 'edit'],
      readonly: obj.isReadonly, noEmpty: true, editable: (state)  => {return obj.isNew(state);},
    },{
      id: 'connoinherit', label: gettext('No inherit?'), type: 'switch', cell: 'switch',
      group: gettext('Definition'), mode: ['properties', 'create', 'edit'], min_version: 90200,
      deps: [['is_partitioned']],
      disabled: function() {
        // Disabled if table is a partitioned table.
        return obj.inTable && obj.top?.sessData.is_partitioned;
      },
      depChange: ()=>{
        if(obj.inTable && obj.top?.sessData.is_partitioned) {
          return {connoinherit: false};
        }
      },
      readonly: obj.isReadonly,
    },{
      // PostgreSQL 18 cannot change whether an existing check constraint
      // is enforced, so there the switch is only editable for a new one.
      id: 'conenforced', label: gettext('Enforced?'), type: 'switch', cell: 'switch',
      group: gettext('Definition'), mode: ['properties', 'create', 'edit'],
      min_version: 180000, readonly: (state)=>{
        return obj.isReadonly(state) && !obj.canAlterEnforced();
      },
    },{
      id: 'convalidated', label: gettext('Don\'t validate?'), type: 'switch', cell: 'switch',
      group: gettext('Definition'), min_version: 90200,
      deps: ['conenforced'],
      depChange: (state, source)=>{
        // A NOT ENFORCED check constraint is never validated.
        if(state.conenforced === false) {
          return {convalidated: true};
        }
        if(!obj.isNew(state) && _.last(source) === 'conenforced') {
          let origData = obj.getOrigData(state);
          // Switching enforcement back restores the original validation,
          // and enforcing a check constraint that was not enforced
          // validates it.
          return {
            convalidated: origData.conenforced === false ?
              false : origData.convalidated,
          };
        }
      },
      readonly: (state)=>{
        if(state.conenforced === false) {
          return true;
        }
        // Enforcing an existing check constraint also validates it.
        if(!obj.isNew(state) && obj.getOrigData(state).conenforced === false) {
          return true;
        }
        // If we are in table edit mode then
        if(obj.inTable && obj.top && !obj.top.isNew()) {
          return !(_.isUndefined(state.oid) || state.convalidated);
        }
        return !obj.isNew(state) && !obj.origData.convalidated;
      },
      mode: ['properties', 'create', 'edit'],
    }];
  }

  validate() {
    return false;
  }
}
