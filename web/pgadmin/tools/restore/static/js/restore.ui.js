/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import gettext from 'sources/gettext';
import { isEmptyString } from 'sources/validators';
import _ from 'lodash';
import { BgProcessManagerEvents, BgProcessManagerProcessState } from '../../../../misc/bgprocess/static/js/BgProcessConstants';

export const TARGET_MODE_NEW_DATABASE = 'new_database';
/* Each check opens a connection and may run pg_restore, so typed paths are
 * checked only once typing pauses. */
export const ARCHIVE_INFO_DELAY = 400;

export class RestoreSectionSchema extends BaseUISchema {
  constructor(fieldOptions={}) {
    super();

    this.fieldOptions = {
      selectedNodeType: undefined,
      targetMode: undefined,
      ...fieldOptions,
    };

    this.selectedNodeType = this.fieldOptions.selectedNodeType;
  }

  get idAttribute() {
    return 'id';
  }

  isDisabled(state) {
    return this.selectedNodeType !== 'function' &&
          this.selectedNodeType !== 'table' &&
          this.selectedNodeType !== 'trigger' &&
          this.selectedNodeType !== 'trigger_function' &&
          (state.only_data || state.only_schema);
  }

  /* A new, empty database has no tables for Data or Post-data alone. */
  needsPreData(state, id) {
    if(this.fieldOptions.targetMode && !state.pre_data) {
      state[id] = false;
      return true;
    }
    return false;
  }

  get baseFields() {
    let obj = this;
    return [{
      id: 'pre_data',
      label: gettext('Pre-data'),
      type: 'switch',
      group: gettext('Sections'),
      inlineGroup: 'sections',
      deps: ['only_data', 'only_schema'],
      disabled: function(state) {
        return obj.isDisabled(state);
      },
    }, {
      id: 'data',
      label: gettext('Data'),
      type: 'switch',
      group: gettext('Sections'),
      inlineGroup: 'sections',
      deps: ['only_data', 'only_schema', 'pre_data'],
      disabled: function(state) {
        return obj.needsPreData(state, 'data') || obj.isDisabled(state);
      },
    }, {
      id: 'post_data',
      label: gettext('Post-data'),
      type: 'switch',
      group: gettext('Sections'),
      inlineGroup: 'sections',
      deps: ['only_data', 'only_schema', 'pre_data'],
      disabled: function(state) {
        return obj.needsPreData(state, 'post_data') || obj.isDisabled(state);
      },
    }];
  }
}

export function getRestoreSectionSchema(fieldOptions) {
  return new RestoreSectionSchema(fieldOptions);
}

export class RestoreTypeObjSchema extends BaseUISchema {
  constructor(fieldOptions={}) {
    super();

    this.fieldOptions = {
      selectedNodeType: undefined,
      targetMode: undefined,
      ...fieldOptions,
    };

    this.selectedNodeType = this.fieldOptions.selectedNodeType;
  }

  get idAttribute() {
    return 'id';
  }

  isDatabaseLevel() {
    return this.selectedNodeType === 'database' ||
      this.selectedNodeType === 'schema' ||
      Boolean(this.fieldOptions.targetMode);
  }

  get baseFields() {
    let obj = this;
    return [{
      id: 'only_data',
      label: gettext('Only data'),
      type: 'switch',
      group: gettext('Type of objects'),
      inlineGroup: 'types_of_data',
      deps: ['pre_data', 'data', 'post_data', 'only_schema', 'only_statistics'],
      disabled: function(state) {
        if(obj.selectedNodeType == 'table') {
          state.only_data = true;
        }
        // A freshly created, empty database has no tables to load data into.
        if(obj.fieldOptions.targetMode) {
          return true;
        }
        return !obj.isDatabaseLevel() ||
          (state.pre_data ||
            state.data ||
            state.post_data ||
            state.only_schema ||
            state.only_statistics
          );
      },
    }, {
      id: 'only_schema',
      label: gettext('Only schema'),
      type: 'switch',
      group: gettext('Type of objects'),
      inlineGroup: 'types_of_data',
      deps: ['pre_data', 'data', 'post_data', 'only_data', 'only_statistics'],
      disabled: function(state) {
        if(obj.selectedNodeType == 'index' || obj.selectedNodeType == 'function') {
          state.only_schema = true;
        }
        return !obj.isDatabaseLevel() ||
          (state.pre_data ||
            state.data ||
            state.post_data ||
            state.only_data ||
            state.only_statistics
          );
      },
    }, {
      id: 'only_statistics',
      label: gettext('Only statistics'),
      type: 'switch',
      group: gettext('Type of objects'),
      inlineGroup: 'types_of_data',
      min_version: 180000,
      deps: ['pre_data', 'data', 'post_data', 'only_data', 'only_schema'],
      disabled: function(state) {
        // Statistics alone leave a new database empty.
        if(obj.fieldOptions.targetMode) {
          return true;
        }
        return !obj.isDatabaseLevel() ||
          (state.pre_data ||
            state.data ||
            state.post_data ||
            state.only_data ||
            state.only_schema
          );
      },
    }];
  }
}

export function getRestoreTypeObjSchema(fieldOptions) {
  return new RestoreTypeObjSchema(fieldOptions);
}

export class RestoreSaveOptSchema extends BaseUISchema {
  constructor(fieldOptions={}, initValues={}) {
    super({
      id: null,
      ...initValues,
    });

    this.fieldOptions = {
      nodeInfo: null,
      targetMode: undefined,
      ...fieldOptions,
    };
  }

  get idAttribute() {
    return 'id';
  }


  get baseFields() {
    let obj = this;
    return [{
      id: 'dns_owner',
      label: gettext('Owner'),
      type: 'switch',
      disabled: false,
      inlineGroup: 'save_options',
      group: gettext('Do not save'),
    }, {
      id: 'dns_privilege',
      label: gettext('Privileges'),
      type: 'switch',
      disabled: false,
      inlineGroup: 'save_options',
      group: gettext('Do not save'),
    }, {
      id: 'dns_tablespace',
      label: gettext('Tablespaces'),
      type: 'switch',
      disabled: false,
      inlineGroup: 'save_options',
      group: gettext('Do not save'),
    }, {
      id: 'dns_comments',
      label: gettext('Comments'),
      type: 'switch',
      disabled: false,
      inlineGroup: 'save_options',
      group: gettext('Do not save'),
      min_version: 110000
    }, {
      id: 'dns_publications',
      label: gettext('Publications'),
      type: 'switch',
      disabled: false,
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 110000
    }, {
      id: 'dns_subscriptions',
      label: gettext('Subscriptions'),
      type: 'switch',
      disabled: false,
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 110000
    }, {
      id: 'dns_security_labels',
      label: gettext('Security labels'),
      type: 'switch',
      disabled: false,
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 110000
    }, {
      id: 'dns_table_access_method',
      label: gettext('Table access methods'),
      type: 'switch',
      disabled: false,
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 150000
    }, {
      id: 'no_policies',
      label: gettext('Row security policies'),
      type: 'switch',
      disabled: false,
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 180000
    }, {
      // pg_restore rejects each of these alongside the matching *Only*
      // switch on the Data/Objects tab, so they follow each other's state.
      id: 'no_data',
      label: gettext('Data'),
      type: 'switch',
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 180000,
      deps: ['only_data'],
      disabled: function(state) {
        return state.only_data;
      },
    }, {
      id: 'no_schema',
      label: gettext('Schema'),
      type: 'switch',
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 180000,
      deps: ['only_schema'],
      disabled: function(state) {
        // A new database needs the schema.
        return Boolean(obj.fieldOptions.targetMode) || state.only_schema;
      },
    }, {
      id: 'no_statistics',
      label: gettext('Statistics'),
      type: 'switch',
      group: gettext('Do not save'),
      inlineGroup: 'save_options',
      min_version: 180000,
      deps: ['only_statistics'],
      disabled: function(state) {
        return state.only_statistics;
      },
    }];
  }
}

export function getRestoreSaveOptSchema(fieldOptions) {
  return new RestoreSaveOptSchema(fieldOptions);
}

export class RestoreDisableOptionSchema extends BaseUISchema {
  constructor(fieldOptions={}, initValues={}) {
    super({
      id: null,
      ...initValues,
    });

    this.fieldOptions = {
      nodeInfo: null,
      ...fieldOptions,
    };
  }

  get idAttribute() {
    return 'id';
  }


  get baseFields() {
    return [{
      id: 'disable_trigger',
      label: gettext('Triggers'),
      type: 'switch',
      disable: false,
      group: gettext('Disable')
    }];
  }
}

export function getRestoreDisableOptionSchema(fieldOptions) {
  return new RestoreDisableOptionSchema(fieldOptions);
}

export class RestoreMiscellaneousSchema extends BaseUISchema {
  constructor(fieldOptions={}, initValues={}) {
    super({
      id: null,
      verbose: true,
      ...initValues,
    });

    this.fieldOptions = {
      nodeInfo: null,
      ...fieldOptions,
    };
  }

  get idAttribute() {
    return 'id';
  }

  get baseFields() {
    return [{
      id: 'verbose',
      label: gettext('Verbose messages'),
      type: 'switch',
      disabled: false,
      group: gettext('Miscellaneous / Behavior'),
    }, {
      id: 'use_set_session_auth',
      label: gettext('Use SET SESSION AUTHORIZATION'),
      type: 'switch',
      disabled: false,
      group: gettext('Miscellaneous / Behavior'),
    }, {
      id: 'exit_on_error',
      label: gettext('Exit on error'),
      type: 'switch',
      disabled: false,
      group: gettext('Miscellaneous / Behavior'),
    }, {
      id: 'exclude_schema',
      label: gettext('Exclude schema'),
      type: 'text',
      disabled: false,
      group: gettext('Miscellaneous / Behavior')
    }];
  }
}

export function getRestoreMiscellaneousSchema(fieldOptions) {
  return new RestoreMiscellaneousSchema(fieldOptions);
}

/* Errors from archive_info arrive as an HTTP error or as success 0. */
function archiveInfoErrorMessage(err) {
  return err?.response?.data?.errormsg ?? err?.message ??
    gettext('Could not read the backup file.');
}

export class RestoreTargetSchema extends BaseUISchema {
  constructor(fieldOptions={}) {
    super();

    this.fieldOptions = {
      archiveInfo: null,
      archiveInfoSeq: {value: 0},
      ...fieldOptions,
    };
  }

  get idAttribute() {
    return 'id';
  }

  /* Settings attached to the database itself only travel with pg_restore's
   * --create, and the Do not save options suppress them there too. */
  settingsNotRestored(state) {
    return state.database !== state.archive_dbname ||
      state.format === 'plain' ||
      Boolean(state.dns_owner || state.dns_privilege || state.dns_comments);
  }

  get baseFields() {
    let obj = this;
    return [{
      id: 'database',
      label: gettext('Database name'),
      type: 'text',
      noEmpty: true,
    }, {
      id: 'settings_note',
      type: 'note',
      text: gettext('Some database settings from the backup (owner, encoding, locale, privileges, comment and configuration) will not be restored.'),
      deps: ['database', 'archive_dbname', 'format', 'dns_owner',
        'dns_privilege', 'dns_comments'],
      visible: (state)=>obj.settingsNotRestored(state),
    }, {
      id: 'replace',
      label: gettext('Replace existing database'),
      type: 'switch',
    }, {
      id: 'archive_dbname',
      type: 'text',
      visible: false,
      exclude: true,
      deps: ['file'],
      depChange: (state, source)=>{
        if(_.isEqual(source, ['file'])) {
          /* The previous file's name must not drive the path rules while
           * the new file is checked, but autofill still compares with it. */
          return {
            archive_error: undefined,
            archive_dbname: undefined,
            prev_archive_dbname: state.archive_dbname === undefined ?
              state.prev_archive_dbname : state.archive_dbname,
          };
        }
      },
      deferredDepChange: (state, source)=>{
        const file = state.file;
        if(!_.isEqual(source, ['file'])) {
          return;
        }
        /* A file chosen again starts a new check, so an older one for the
         * same name must not apply. */
        const latest = obj.fieldOptions.archiveInfoSeq;
        const seq = ++latest.value;
        if(isEmptyString(file)) {
          return;
        }
        const skip = ()=>({});
        const isLatest = (current)=>(
          latest.value === seq && current.file === file);
        return new Promise((resolve)=>setTimeout(resolve, ARCHIVE_INFO_DELAY))
          .then(()=>{
            if(latest.value !== seq) return skip;
            return obj.fieldOptions.archiveInfo(file).then((info)=>(current)=>{
              if(!isLatest(current)) return {};
              const changes = {archive_dbname: info.dbname, archive_error: undefined};
              if(isEmptyString(current.database) ||
                  current.database === current.prev_archive_dbname) {
                changes.database = info.dbname ?? '';
              }
              if(info.format === 'plain') {
                Object.assign(changes, {
                  format: 'plain', no_of_jobs: undefined, role: undefined,
                });
              } else if(current.format === 'plain') {
                changes.format = 'custom';
              }
              return changes;
            }, (err)=>(current)=>(
              isLatest(current) ?
                {archive_error: archiveInfoErrorMessage(err)} : {}
            ));
          });
      },
    }];
  }
}

/* For UtilityView's onSaveError: confirm a replace the server asked about,
 * then resend bound to the oid of the database the user agreed to drop. */
export function confirmReplaceOnSaveError(notifier, serverLabel) {
  return (err, data)=>{
    const body = err?.response?.data?.data;
    if(body?.reason !== 'needs_confirmation') {
      return Promise.resolve(undefined);
    }
    return new Promise((resolve)=>{
      notifier.confirm(
        gettext('Drop and Restore'),
        gettext(
          'Drop database "%s" on server "%s" and replace it with the contents of %s? This cannot be undone.',
          _.escape(data.database), _.escape(serverLabel), _.escape(data.file)
        ),
        ()=>resolve({confirmed_oid: body.oid}),
        ()=>resolve(false),
        gettext('Drop and Restore'),
        gettext('Cancel'),
      );
    });
  };
}

/* Call refresh once the given background job has ended. */
export function refreshWhenJobEnds(bgProcessManager, jobId, refresh) {
  const endStates = [
    BgProcessManagerProcessState.PROCESS_FINISHED,
    BgProcessManagerProcessState.PROCESS_FAILED,
    BgProcessManagerProcessState.PROCESS_TERMINATED,
  ];
  let done = false, seen = false;
  const listener = ()=>{
    const proc = bgProcessManager.procList.find((p)=>p.id == jobId);
    seen = seen || Boolean(proc);
    /* Not listed until the next sync; gone after that means acknowledged,
     * which only an ended job can be. */
    const ended = proc ? endStates.includes(proc.process_state) : seen;
    if(done || !ended) return;
    done = true;
    bgProcessManager.deregisterListener(
      BgProcessManagerEvents.LIST_UPDATED, listener);
    refresh();
  };
  bgProcessManager.registerListener(
    BgProcessManagerEvents.LIST_UPDATED, listener);
}

//Restore Schema
export default class RestoreSchema extends BaseUISchema {

  constructor(restoreSectionSchema, restoreTypeObjSchema, restoreSaveOptSchema, restoreDisableOptionSchema, restoreMiscellaneousSchema, fieldOptions = {}, treeNodeInfo={}, pgBrowser=null) {
    super({
      custom: false,
      file: undefined,
      role: undefined,
      format: 'custom',
      verbose: true,
      blobs: true,
      encoding: undefined,
      database: undefined,
      schemas: undefined,
      tables: undefined,
      functions: undefined,
      triggers: undefined,
      trigger_funcs: undefined,
      indexes: undefined,
      ...(fieldOptions.targetMode ? {replace: false} : {}),
    });

    this.fieldOptions = {
      encoding: null,
      role: null,
      targetMode: undefined,
      archiveInfo: null,
      ...fieldOptions,
    };

    this.getSectionSchema = restoreSectionSchema;
    this.getRestoreTypeObjSchema = restoreTypeObjSchema;
    this.getRestoreSaveOptSchema = restoreSaveOptSchema;
    this.getRestoreDisableOptionSchema = restoreDisableOptionSchema;
    this.getRestoreMiscellaneousSchema = restoreMiscellaneousSchema;
    this.treeNodeInfo = treeNodeInfo;
    this.pgBrowser = pgBrowser;
    /* baseFields builds a new target schema on every call, so the latest
     * backup file check is tracked here. */
    this.archiveInfoSeq = {value: 0};

    this.formatOptions = this.getFormatOptions();
  }

  get idAttribute() {
    return 'id';
  }

  isPlainFormat(state) {
    return state.format == 'plain';
  }

  /* pg_restore creates the database itself (--create) when the backup is
   * restored under its own name, and rejects --single-transaction then. */
  restoresWithCreate(state) {
    return Boolean(this.fieldOptions.targetMode) &&
      state.format !== 'plain' &&
      !isEmptyString(state.archive_dbname) &&
      state.database === state.archive_dbname;
  }

  getFormatOptions() {
    const options = [{
      label: gettext('Custom or tar'),
      value: 'custom',
    }, {
      label: gettext('Directory'),
      value: 'directory',
    }];

    if(this.fieldOptions.nodeType == 'database' || this.fieldOptions.targetMode) {
      options.splice(1, 0, {
        label: gettext('Plain'),
        value: 'plain',
      });
    }

    return options;
  }

  get baseFields() {
    let obj = this;
    const targetFields = obj.fieldOptions.targetMode ? [{
      type: 'nested-fieldset',
      label: gettext('Target'),
      schema: new RestoreTargetSchema({
        archiveInfo: obj.fieldOptions.archiveInfo,
        archiveInfoSeq: obj.archiveInfoSeq,
      }),
      visible: true,
    }] : [];
    return [...targetFields, {
      id: 'format',
      label: gettext('Format'),
      disabled: false,type: 'select',
      controlProps: { allowClear: false, width: '100%' },
      options: this.formatOptions,
      depChange: (state) => {
        if(state.format == 'plain') {
          return {
            no_of_jobs: undefined,
            role: undefined,
          };
        }
      }
    }, {
      id: 'file',
      label: gettext('Filename'),
      type: (state) => {
        return {
          type: 'file',
          controlProps: {
            dialogType: state.format == 'directory' ? 'select_folder' : 'select_file',
            dialogPurpose: 'backup',
            supportedTypes: ['*', 'backup', 'sql', 'patch'],
            dialogTitle: 'Select file',
          }
        };
      },
      disabled: false,
      deps: ['format'],
    }, {
      id: 'no_of_jobs',
      label: gettext('Number of jobs'),
      type: 'int',
      disabled: obj.isPlainFormat,
    }, {
      id: 'role',
      label: gettext('Role name'),
      node: 'role',
      type: 'select',
      options: obj.fieldOptions.role,
      controlProps: {
        allowClear: false,
      },
      disabled: obj.isPlainFormat,
    }, {
      id: 'data-options', type: 'group', label: gettext('Data Options'),
      disabled: function(state) {
        return obj.isPlainFormat(state);
      }, deps: ['format']
    }, {
      type: 'nested-fieldset',
      label: gettext('Sections'),
      group: 'data-options',
      schema:obj.getSectionSchema(),
      visible: true,
    }, {
      type: 'nested-fieldset',
      label: gettext('Type of objects'),
      group: 'data-options',
      schema:obj.getRestoreTypeObjSchema(),
      visible: true,
    }, {
      type: 'nested-fieldset',
      label: gettext('Do not save'),
      group: 'data-options',
      schema:obj.getRestoreSaveOptSchema(),
      visible: true,
    }, {
      id: 'query-options', type: 'group', label: gettext('Query Options'),
      disabled: function(state) {
        return obj.isPlainFormat(state);
      }, deps: ['format']
    }, {
      id: 'include_create_database',
      label: gettext('Include CREATE DATABASE statement'),
      type: 'switch',
      group: 'query-options',
      visible: !obj.fieldOptions.targetMode,
    }, {
      id: 'clean',
      label: gettext('Clean before restore'),
      type: 'switch',
      group: 'query-options',
      inlineGroup: 'clean',
      visible: !obj.fieldOptions.targetMode,
      disabled: function(state) {
        if(obj.selectedNodeType === 'function' || obj.selectedNodeType === 'trigger_function') {
          state.clean = true;
          return true;
        }
      },
    }, {
      id: 'if_exists',
      label: gettext('Include IF EXISTS clause'),
      type: 'switch',
      group: 'query-options',
      inlineGroup: 'clean',
      visible: !obj.fieldOptions.targetMode,
      deps: ['clean'],
      disabled: function(state) {
        if (state.clean) {
          return false;
        }
        state.if_exists = false;
        return true;
      },
    }, {
      id: 'single_transaction',
      label: gettext('Single transaction'),
      type: 'switch',
      group: 'query-options',
      deps: ['database', 'archive_dbname', 'format'],
      disabled: function(state) {
        if(obj.restoresWithCreate(state)) {
          state.single_transaction = false;
          return true;
        }
        return false;
      },
    }, {
      id: 'table-options', type: 'group', label: gettext('Table Options'),
      disabled: function(state) {
        return obj.isPlainFormat(state);
      }, deps: ['format']
    }, {
      id: 'enable_row_security',
      label: gettext('Enable row security'),
      type: 'switch',
      disabled: false,
      group: 'table-options',
    }, {
      id: 'no_data_fail_table',
      label: gettext('No data for failed tables'),
      type: 'switch',
      disabled: false,
      group: 'table-options',
    }, {
      id: 'options', type: 'group', label: gettext('Options'),
      disabled: function(state) {
        return obj.isPlainFormat(state);
      }, deps: ['format']
    }, {
      type: 'nested-fieldset',
      label: gettext('Disable'),
      group: 'options',
      schema:obj.getRestoreDisableOptionSchema(),
      visible: true
    }, {
      type: 'nested-fieldset',
      label: gettext('Miscellaneous / Behavior'),
      group: 'options',
      schema:obj.getRestoreMiscellaneousSchema(),
      visible: true
    }];
  }

  validate(state, setError) {
    if (isEmptyString(state.service)) {
      let errmsg = null;
      /* events validation*/
      if (!state.file) {
        errmsg = gettext('Please provide a filename.');
        setError('file', errmsg);
        return true;
      } else if (this.fieldOptions.targetMode && state.archive_error) {
        setError('file', state.archive_error);
        return true;
      } else {
        setError('file', null);
      }
    }
  }
}
