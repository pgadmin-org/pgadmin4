/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL License
//
//////////////////////////////////////////////////////////////


import pgAdmin from 'sources/pgadmin';
import RestoreSchema, {getRestoreSaveOptSchema, getRestoreDisableOptionSchema, getRestoreMiscellaneousSchema, getRestoreTypeObjSchema, getRestoreSectionSchema, confirmReplaceOnSaveError, refreshWhenJobEnds, ARCHIVE_INFO_DELAY} from '../../../pgadmin/tools/restore/static/js/restore.ui';
import {BgProcessManagerEvents, BgProcessManagerProcessState} from '../../../pgadmin/misc/bgprocess/static/js/BgProcessConstants';
import {getCreateView, typeFastWithoutAct} from '../genericFunctions';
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
    ()=>getRestoreSectionSchema({selectedNodeType: 'coll-database', targetMode}),
    ()=>getRestoreTypeObjSchema({selectedNodeType: 'coll-database', targetMode}),
    ()=>getRestoreSaveOptSchema({nodeInfo: {server: {version: 11000}}, targetMode}),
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

  /* As the reducer does on a file change: depChange, then the deferred
   * change, whose result is applied to the state current when it resolves. */
  const changeFile = (schema, state)=>{
    const f = field(schema, 'archive_dbname');
    const next = {...state, ...f.depChange(state, ['file'])};
    return {next, pending: f.deferredDepChange(next, ['file'], next, {})};
  };

  const runArchiveInfo = async (schema, state, current)=>{
    jest.useFakeTimers();
    try {
      const {next, pending} = changeFile(schema, state);
      await jest.advanceTimersByTimeAsync(ARCHIVE_INFO_DELAY);
      const resolveChanges = await pending;
      return resolveChanges(current ?? next);
    } finally {
      jest.useRealTimers();
    }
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
    /* The dialog focuses its first input after a delay; typing must not
     * race it, or the rest of the path lands in Database name. */
    await waitFor(()=>{
      expect(document.activeElement).toBe(ctrl.container.querySelector('[name="database"]'));
    });
    const fileInput = ctrl.container.querySelector('[name="file"]');
    await user.type(fileInput, 'a.dump');
    await waitFor(()=>{
      expect(ctrl.container.querySelector('[name="database"]').value).toBe('app');
    });
    expect(archiveInfo).toHaveBeenCalledTimes(1);
    expect(archiveInfo).toHaveBeenCalledWith('a.dump');
  });

  it('fills the database name in the rendered dialog after a fast typed path', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'hc_src'});
    const {ctrl} = await getCreateView(createSchemaObj('new_database', archiveInfo));
    await typeFastWithoutAct(ctrl.container.querySelector('[name="file"]'), '/tmp/hc_src.dump');
    await waitFor(()=>{
      expect(ctrl.container.querySelector('[name="database"]').value).toBe('hc_src');
    }, {timeout: ARCHIVE_INFO_DELAY + 1000});
    expect(archiveInfo).toHaveBeenCalledTimes(1);
    expect(archiveInfo).toHaveBeenCalledWith('/tmp/hc_src.dump');
    /* setup-jest spies on console.error; React reports an update loop there. */
    const messages = console.error.mock.calls.map((args)=>String(args[0]));
    expect(messages.filter((m)=>m.includes('Maximum update depth'))).toEqual([]);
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

  it('disables the options that restore no schema in new database mode', ()=>{
    const schema = createSchemaObj('new_database');
    for(const id of ['only_statistics', 'no_schema']) {
      expect(field(schema, id).disabled({})).toBe(true);
    }
    for(const id of ['data', 'post_data']) {
      const state = {[id]: true};
      expect(field(schema, id).disabled(state)).toBe(true);
      expect(state[id]).toBe(false);
      expect(field(schema, id).disabled({pre_data: true, [id]: true})).toBeFalsy();
    }
    expect(field(schema, 'pre_data').disabled({})).toBeFalsy();

    const existing = createSchemaObj(undefined);
    expect(field(existing, 'data').disabled({})).toBeFalsy();
    expect(field(existing, 'no_schema').disabled({})).toBeFalsy();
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

  it('clears the previous backup\'s name when the backup gives none', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: null});
    const schema = createSchemaObj('new_database', archiveInfo);
    const changes = await runArchiveInfo(schema, {
      file: 'b.dump', format: 'custom', database: 'old', archive_dbname: 'old',
    });
    expect(changes).toEqual(expect.objectContaining({database: '', archive_dbname: null}));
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
    expect(await runArchiveInfo(schema, {file: 'a.dump'}, {file: 'b.dump'})).toEqual({});
  });

  it('ignores an older archive_info failure for a file chosen again', async ()=>{
    let rejectFirst;
    const archiveInfo = jest.fn()
      .mockReturnValueOnce(new Promise((_resolve, reject)=>{ rejectFirst = reject; }))
      .mockResolvedValueOnce({format: 'archive', dbname: 'app'});
    const schema = createSchemaObj('new_database', archiveInfo);
    jest.useFakeTimers();
    try {
      const first = changeFile(schema, {format: 'custom', file: 'a.dump'});
      await jest.advanceTimersByTimeAsync(ARCHIVE_INFO_DELAY);
      const other = changeFile(schema, {...first.next, file: 'b.dump'});
      const again = changeFile(schema, {...other.next, file: 'a.dump'});
      await jest.advanceTimersByTimeAsync(ARCHIVE_INFO_DELAY);
      const current = {...again.next, archive_error: 'stale'};
      expect((await again.pending)(current)).toEqual(
        expect.objectContaining({archive_dbname: 'app', archive_error: undefined}));
      rejectFirst(new Error('not a backup'));
      expect((await first.pending)(again.next)).toEqual({});
      expect(archiveInfo).toHaveBeenCalledTimes(2);
    } finally {
      jest.useRealTimers();
    }
  });

  it('calls archive_info once, for the last file, after quick changes', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'app'});
    const schema = createSchemaObj('new_database', archiveInfo);
    jest.useFakeTimers();
    try {
      let state = {format: 'custom'};
      const pending = [];
      for(const file of ['/', '/ho', '/home/a.dump']) {
        const changed = changeFile(schema, {...state, file});
        state = changed.next;
        pending.push(changed.pending);
      }
      await jest.advanceTimersByTimeAsync(ARCHIVE_INFO_DELAY);
      const results = await Promise.all(pending);
      expect(archiveInfo).toHaveBeenCalledTimes(1);
      expect(archiveInfo).toHaveBeenCalledWith('/home/a.dump');
      expect(results[2](state)).toEqual(expect.objectContaining({database: 'app'}));
    } finally {
      jest.useRealTimers();
    }
  });

  it('forgets the previous backup\'s name while the new file is checked', ()=>{
    const schema = createSchemaObj('new_database');
    const onFileChange = field(schema, 'archive_dbname').depChange;
    let state = {file: 'b.dump', format: 'custom', database: 'old', archive_dbname: 'old', single_transaction: true};
    state = {...state, ...onFileChange(state, ['file'])};
    expect(state.archive_dbname).toBeUndefined();
    expect(field(schema, 'single_transaction').disabled(state)).toBe(false);

    state = {...state, file: 'bc.dump', ...onFileChange({...state, file: 'bc.dump'}, ['file'])};
    expect(state.archive_dbname).toBeUndefined();
  });

  it('still replaces the previous backup\'s name after several quick changes', async ()=>{
    const archiveInfo = jest.fn().mockResolvedValue({format: 'archive', dbname: 'new'});
    const schema = createSchemaObj('new_database', archiveInfo);
    const onFileChange = field(schema, 'archive_dbname').depChange;
    let state = {file: 'b', format: 'custom', database: 'old', archive_dbname: 'old'};
    state = {...state, ...onFileChange(state, ['file'])};
    const changes = await runArchiveInfo(schema, {...state, file: 'b.dump'});
    expect(changes).toEqual(expect.objectContaining({database: 'new', archive_dbname: 'new'}));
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

  it('resolves false on cancel, so the dialog shows no error', async ()=>{
    const notifier = {confirm: jest.fn((title, text, onOk, onCancel)=>onCancel())};
    const onSaveError = confirmReplaceOnSaveError(notifier, 'PG 17');
    expect(await onSaveError(conflict({reason: 'needs_confirmation', oid: 1}), formData)).toBe(false);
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
    [BgProcessManagerProcessState.PROCESS_TERMINATED],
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

  it('waits for a job not yet listed, then refreshes and deregisters when it disappears', ()=>{
    const manager = makeManager();
    const refresh = jest.fn();
    refreshWhenJobEnds(manager, 'job1', refresh);

    manager.fire();
    expect(manager.listeners).toHaveLength(1);

    manager.procList = [{id: 'job1', process_state: BgProcessManagerProcessState.PROCESS_STARTED}];
    manager.fire();
    manager.procList = [];
    manager.fire();
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(manager.listeners).toHaveLength(0);
  });
});
