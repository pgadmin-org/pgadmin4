/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL License
//
//////////////////////////////////////////////////////////////


import pgAdmin from 'sources/pgadmin';
import RestoreSchema, {getRestoreSaveOptSchema, getRestoreDisableOptionSchema, getRestoreMiscellaneousSchema, getRestoreTypeObjSchema, getRestoreSectionSchema, confirmReplaceOnSaveError, refreshWhenJobEnds} from '../../../pgadmin/tools/restore/static/js/restore.ui';
import {BgProcessManagerEvents, BgProcessManagerProcessState} from '../../../pgadmin/misc/bgprocess/static/js/BgProcessConstants';
import {getCreateView} from '../genericFunctions';
import {waitFor} from '@testing-library/react';

describe('RestoreSchema', ()=>{

  const createSchemaObj = () => new RestoreSchema(
    ()=>getRestoreSectionSchema({selectedNodeType: 'table'}),
    ()=>getRestoreTypeObjSchema({selectedNodeType: 'table'}),
    ()=>getRestoreSaveOptSchema({nodeInfo: {server: {version: 11000}}}),
    ()=>getRestoreDisableOptionSchema({nodeInfo: {server: {version: 11000}}}),
    ()=>getRestoreMiscellaneousSchema({nodeInfo: {server: {version: 11000}}}),
    {
      role: ()=>[],
      encoding: ()=>[],
      nodeType: '',
    },
    {server: {version: 11000}},
    pgAdmin.pgBrowser
  );

  it('restore dialog', async ()=>{
    await getCreateView(createSchemaObj());
  });

  it('restore validate', () => {
    let restoreSchemaObj = createSchemaObj();
    let state = { file: undefined }; //validating for empty file
    let setError = jest.fn();

    restoreSchemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('file', 'Please provide a filename.');

    state.file = '/home/dir/restore.sql'; //validating for valid file name
    restoreSchemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('file', null);
  });
});

describe('RestoreSchema restoring into a new database', ()=>{

  const createSchemaObj = (targetMode, archiveInfo=jest.fn()) => new RestoreSchema(
    ()=>getRestoreSectionSchema({selectedNodeType: 'coll-database'}),
    ()=>getRestoreTypeObjSchema({selectedNodeType: 'coll-database', targetMode}),
    ()=>getRestoreSaveOptSchema({nodeInfo: {server: {version: 11000}}}),
    ()=>getRestoreDisableOptionSchema({nodeInfo: {server: {version: 11000}}}),
    ()=>getRestoreMiscellaneousSchema({nodeInfo: {server: {version: 11000}}}),
    {
      role: ()=>[],
      encoding: ()=>[],
      nodeType: 'coll-database',
      targetMode,
      archiveInfo,
    },
    {server: {version: 11000}},
    pgAdmin.pgBrowser
  );

  const allFields = (schema)=>schema.fields.flatMap(
    (f)=>(f.schema ? [f, ...allFields(f.schema)] : [f])
  );
  const field = (schema, id)=>allFields(schema).find((f)=>f.id == id);
  const isVisible = (f, state={})=>(
    typeof f.visible === 'function' ? f.visible(state) : f.visible !== false
  );

  const runArchiveInfo = async (schema, state)=>{
    const f = field(schema, 'archive_dbname');
    const resolveChanges = await f.deferredDepChange(state, ['file'], state, {});
    return resolveChanges(state);
  };

  it('has no replace field and no database field without targetMode', ()=>{
    const schema = createSchemaObj(undefined);
    expect(field(schema, 'replace')).toBeUndefined();
    expect(field(schema, 'database')).toBeUndefined();
    expect(isVisible(field(schema, 'include_create_database'))).toBe(true);
  });

  it('renders the dialog in new database mode', async ()=>{
    await getCreateView(createSchemaObj('new_database'));
  });

  it('fills the database name in the rendered dialog when a file is typed', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'app'});
    const {ctrl, user} = await getCreateView(createSchemaObj('new_database', archiveInfo));
    const fileInput = ctrl.container.querySelector('[name="file"]');
    await user.type(fileInput, 'a.dump');
    await waitFor(()=>{
      expect(ctrl.container.querySelector('[name="database"]').value).toBe('app');
    });
    expect(archiveInfo).toHaveBeenLastCalledWith('a.dump');
  });

  it('hides the options that cannot apply in new database mode', ()=>{
    const schema = createSchemaObj('new_database');
    expect(field(schema, 'replace')).toBeDefined();
    expect(field(schema, 'database')).toBeDefined();
    for(const id of ['include_create_database', 'clean', 'if_exists']) {
      expect(isVisible(field(schema, id))).toBe(false);
    }
  });

  it('disables data only in new database mode', ()=>{
    const schema = createSchemaObj('new_database');
    expect(field(schema, 'only_data').disabled({})).toBe(true);
    expect(field(schema, 'only_schema').disabled({})).toBeFalsy();
  });

  it('disables single transaction only when restoring under the backup\'s own name', ()=>{
    const schema = createSchemaObj('new_database');
    const disabled = field(schema, 'single_transaction').disabled;
    const pathB = {format: 'custom', database: 'app', archive_dbname: 'app', single_transaction: true};
    expect(disabled(pathB)).toBe(true);
    expect(pathB.single_transaction).toBe(false);
    expect(disabled({format: 'custom', database: 'other', archive_dbname: 'app'})).toBe(false);
    expect(disabled({format: 'plain', database: 'app', archive_dbname: 'app'})).toBe(false);
  });

  it('fills the database name from the backup when it is empty', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'app'});
    const schema = createSchemaObj('new_database', archiveInfo);
    const changes = await runArchiveInfo(schema, {file: 'a.dump', format: 'custom'});
    expect(archiveInfo).toHaveBeenCalledWith('a.dump');
    expect(changes).toEqual(expect.objectContaining({database: 'app', archive_dbname: 'app'}));
  });

  it('replaces a name that still equals the previous backup\'s name', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'new'});
    const schema = createSchemaObj('new_database', archiveInfo);
    const changes = await runArchiveInfo(schema, {
      file: 'b.dump', format: 'custom', database: 'old', archive_dbname: 'old',
    });
    expect(changes).toEqual(expect.objectContaining({database: 'new', archive_dbname: 'new'}));
  });

  it('leaves a typed database name alone', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'app'});
    const schema = createSchemaObj('new_database', archiveInfo);
    const changes = await runArchiveInfo(schema, {
      file: 'a.dump', format: 'custom', database: 'typed', archive_dbname: 'old',
    });
    expect(changes.database).toBeUndefined();
    expect(changes.archive_dbname).toBe('app');
  });

  it('sets the format to plain for a plain backup', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'plain', dbname: null});
    const schema = createSchemaObj('new_database', archiveInfo);
    const changes = await runArchiveInfo(schema, {file: 'a.sql', format: 'custom'});
    expect(changes).toEqual(expect.objectContaining({format: 'plain', archive_dbname: null}));
  });

  it('shows the settings note only when settings will not be restored', ()=>{
    const schema = createSchemaObj('new_database');
    const note = field(schema, 'settings_note');
    expect(note.text).toBe('Some database settings from the backup (owner, encoding, locale, privileges, comment and configuration) will not be restored.');
    const same = {format: 'custom', database: 'app', archive_dbname: 'app'};
    expect(isVisible(note, same)).toBe(false);
    expect(isVisible(note, {...same, database: 'other'})).toBe(true);
    expect(isVisible(note, {...same, format: 'plain'})).toBe(true);
    for(const opt of ['dns_owner', 'dns_privilege', 'dns_comments']) {
      expect(isVisible(note, {...same, [opt]: true})).toBe(true);
    }
  });

  it('blocks the restore on an archive_info failure until another file is chosen', async ()=>{
    const archiveInfo = jest.fn().mockRejectedValue(new Error('not a backup'));
    const schema = createSchemaObj('new_database', archiveInfo);
    let state = {file: 'bad.dump', format: 'custom', database: 'x'};
    state = {...state, ...await runArchiveInfo(schema, state)};

    const setError = jest.fn();
    expect(schema.validate(state, setError)).toBe(true);
    expect(setError).toHaveBeenCalledWith('file', 'not a backup');

    const onFileChange = field(schema, 'archive_dbname').depChange;
    state = {...state, file: 'good.dump', ...onFileChange({...state, file: 'good.dump'}, ['file'])};
    setError.mockClear();
    expect(schema.validate(state, setError)).toBeFalsy();
    expect(setError).not.toHaveBeenCalledWith('file', 'not a backup');
  });

  it('ignores an archive_info result for a file no longer chosen', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'app'});
    const schema = createSchemaObj('new_database', archiveInfo);
    const f = field(schema, 'archive_dbname');
    const resolveChanges = await f.deferredDepChange({file: 'a.dump'}, ['file'], {}, {});
    expect(resolveChanges({file: 'b.dump'})).toEqual({});
  });
});

describe('confirmReplaceOnSaveError', ()=>{
  const conflict = (data)=>({response: {status: 409, data: {success: 0, errormsg: 'msg', data}}});
  const formData = {database: 'app', file: 'app.dump'};

  it('asks to drop and restore, and resends with the oid on OK', async ()=>{
    const notifier = {confirm: jest.fn((title, text, onOk)=>onOk())};
    const onSaveError = confirmReplaceOnSaveError(notifier, 'PG 17');
    const extra = await onSaveError(conflict({reason: 'needs_confirmation', oid: 1234}), formData);
    expect(extra).toEqual({confirmed_oid: 1234});
    const [title, text, , , okLabel] = notifier.confirm.mock.calls[0];
    expect(title).toBe('Drop and Restore');
    expect(okLabel).toBe('Drop and Restore');
    expect(text).toBe('Drop database "app" on server "PG 17" and replace it with the contents of app.dump? This cannot be undone.');
  });

  it('resolves undefined on cancel', async ()=>{
    const notifier = {confirm: jest.fn((title, text, onOk, onCancel)=>onCancel())};
    const onSaveError = confirmReplaceOnSaveError(notifier, 'PG 17');
    expect(await onSaveError(conflict({reason: 'needs_confirmation', oid: 1}), formData)).toBeUndefined();
  });

  it('resolves undefined without asking for other reasons', async ()=>{
    const notifier = {confirm: jest.fn()};
    const onSaveError = confirmReplaceOnSaveError(notifier, 'PG 17');
    for(const reason of ['exists', 'protected', 'sessions']) {
      expect(await onSaveError(conflict({reason}), formData)).toBeUndefined();
    }
    expect(await onSaveError(new Error('network'), formData)).toBeUndefined();
    expect(notifier.confirm).not.toHaveBeenCalled();
  });

  it('escapes names in the confirmation text', async ()=>{
    const notifier = {confirm: jest.fn((title, text, onOk)=>onOk())};
    await confirmReplaceOnSaveError(notifier, 'S')(
      conflict({reason: 'needs_confirmation', oid: 1}), {database: '<b>x</b>', file: 'f'});
    expect(notifier.confirm.mock.calls[0][1]).toContain('&lt;b&gt;x&lt;/b&gt;');
  });
});

describe('refreshWhenJobEnds', ()=>{
  const makeManager = ()=>{
    const listeners = [];
    return {
      procList: [],
      registerListener: jest.fn((ev, cb)=>listeners.push(cb)),
      deregisterListener: jest.fn((ev, cb)=>listeners.splice(listeners.indexOf(cb), 1)),
      fire: ()=>[...listeners].forEach((cb)=>cb()),
      listeners,
    };
  };

  it.each([
    [BgProcessManagerProcessState.PROCESS_FINISHED],
    [BgProcessManagerProcessState.PROCESS_FAILED],
  ])('refreshes once and deregisters when the job reaches state %s', (endState)=>{
    const manager = makeManager();
    const refresh = jest.fn();
    refreshWhenJobEnds(manager, 'job1', refresh);
    expect(manager.registerListener).toHaveBeenCalledWith(BgProcessManagerEvents.LIST_UPDATED, expect.any(Function));

    manager.procList = [{id: 'job1', process_state: BgProcessManagerProcessState.PROCESS_STARTED}];
    manager.fire();
    expect(refresh).not.toHaveBeenCalled();

    manager.procList = [
      {id: 'other', process_state: BgProcessManagerProcessState.PROCESS_FINISHED},
      {id: 'job1', process_state: endState},
    ];
    manager.fire();
    manager.fire();
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(manager.listeners).toHaveLength(0);
  });
});
