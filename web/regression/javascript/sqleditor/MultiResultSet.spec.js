/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

jest.mock('sources/url_for', () => jest.fn((name, args)=> name === 'sqleditor.result_set'
  ? '/result/' + [args.trans_id, args.execution_id, args.index].join('/') : '/' + name));
jest.mock('sources/api_instance', ()=>jest.fn());
jest.mock('sources/DownloadUtils', ()=>({downloadFileStream: jest.fn()}));
const mockNotifier = {errorText: jest.fn(),success:jest.fn(),info:jest.fn()};
jest.mock('sources/PgAdminProvider', ()=>({usePgAdmin: ()=>({Browser: {notifier: mockNotifier}})}));
jest.mock('sources/components/ReactCodeMirror', ()=>()=>null);
jest.mock('sources/components/JsonEditor', ()=>()=>null);
const mockOpenTab = jest.fn();
jest.mock('sources/helpers/Layout', ()=>({LayoutDockerContext: require('react').createContext({
  isTabOpen: ()=>false, openTab: (...args)=>mockOpenTab(...args),
})}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent', ()=>{
  const React = require('react');
  return {QueryToolContext: React.createContext(null), QueryToolEventsContext: React.createContext(null)};
});
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GeometryViewer', ()=>({GeometryViewer: ()=>null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GraphVisualiser', ()=>({GraphVisualiser: ()=>null}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSetToolbar', ()=>({
  ResultSetToolbar: ({canEdit})=><span>{canEdit ? 'Editable' : 'Locked'}</span>,
}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolDataGrid', ()=>({
  __esModule: true, GRID_ROW_SELECT_KEY: '_id',
  default: ({columns, rows, onRowsChange, onSelectedRowsChange})=><div role="grid" data-testid="grid"
    data-values={rows.map(item=>item.value).join()}>
    {columns[0]?.name} {rows[0]?.value}
    <input aria-label="edit first row" value="" onChange={e=>onRowsChange(
      [{...rows[0],value:Number(e.target.value)},...rows.slice(1)],{indexes:[0],column:columns[0]})} />
    <input type="checkbox" aria-label="select first row" checked={false}
      onChange={()=>onSelectedRowsChange(new Set([rows[0]._id]))} />
  </div>,
}));

import React from 'react';
import { render, fireEvent, screen, waitFor } from '@testing-library/react';
import pgAdmin from 'sources/pgadmin';
import Theme from 'sources/Theme';
import getApiInstance from 'sources/api_instance';
import DownloadUtils from 'sources/DownloadUtils';
import { QueryToolContext, QueryToolEventsContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent';
import { PANELS, QUERY_TOOL_EVENTS as events } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolConstants';
import { ResultSet, ResultSetUtils } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet';
import { applySave, editPermissions, getManifest, resultParams, resultUrl, retainsResults, SavedChanges } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/resultSets';

const row = (index, count=1)=>({index, kind:'rows', available:true, command_tag:'SELECT '+count, row_count:count});
const command = {index:1, kind:'command', command_tag:'UPDATE 2', rows_affected:2, available:false};
const batch = {execution_id:'run', result_sets:[row(0), command, row(2,0)], active_result_index:2};
const response = data=>({data:{success:1, data}});
const grid = {status:'Success', colinfo:[{name:'value', pos:0, is_editable:true}], result:[], rows_affected:0,
  primary_keys:{value:'int'}, additional_messages:null};
const manifest = getManifest(batch, true);

describe('Result manifest', ()=>{
  it.each([
    ['disabled', batch, false],
    ['legacy', {}, true],
    ['server cursor', {execution_id:'a', result_sets:[]}, true],
    ['commands only', {...batch, result_sets:[command]}, true],
  ])('omits snapshot parameters for %s', (_case, payload, enabled)=>{
    expect(resultParams(getManifest(payload, enabled))).toEqual({});
  });

  it.each([
    ['single', [row(0)], true],
    ['SET followed by SELECT', [command,row(2)], true],
    ['trailing command', [row(0),command], false],
    ['multiple rows', batch.result_sets, false],
  ])('checks editing for %s', (_case, sets, editable)=>{
    const info = getManifest({...batch,result_sets:sets}, true);
    expect(editPermissions(grid,info)).toEqual({can_edit:editable,can_insert:editable});
  });

  it.each([
    ['allowed by the server', {can_edit:true}, true, true],
    ['the preference is off', {can_edit:true}, false, false],
    ['the server says nothing', {}, true, false],
    ['cut off by the row limit', {can_edit:true,rows_truncated:true}, true, false],
    ['no primary key', {can_edit:true,primary_keys:null}, true, false],
  ])('checks editing one of several sets: %s', (_case, data, preference, editable)=>{
    expect(editPermissions({...grid,...data},manifest,preference).can_edit).toBe(editable);
    expect(editPermissions({...grid,...data},{...manifest,readOnly:true},preference).can_edit).toBe(false);
  });

  it('honours server refusal despite primary keys', ()=>{
    expect(editPermissions({...grid,can_edit:false}, null).can_edit).toBe(false);
  });

  it('keeps an empty SELECT available', ()=>{
    expect(resultParams(manifest)).toEqual({execution_id:'run', result_index:2});
  });

  it('uses the active trailing command without a row cursor', ()=>{
    expect(getManifest({...batch,active_result_index:1,result_sets:[row(0),command]},true).command).toBe(command);
  });

  it('does not preserve a different run', ()=>{
    expect(retainsResults(manifest,{...batch,execution_id:'other',active_result_index:null})).toBe(false);
  });

  it('appends both identifiers to a graph URL with a limit', ()=>{
    expect(resultUrl('/graph?limit=10',{execution_id:'a b',result_index:0})).toBe('/graph?limit=10&execution_id=a+b&result_index=0');
  });
});

describe('Saved changes', ()=>{
  const rows = [1,2,3].map(id=>({id,name:'n'+id,_id:'c'+id}));
  const save = (saved, changes, before)=>{
    const added = Object.fromEntries(Object.entries(changes.updated||{}).map(([pk,change])=>[pk,change.data]));
    const after = applySave(before,changes,[{row_added:added}],'_id');
    saved.add(changes,after,['id'],'_id');
    return after;
  };
  const update = (id, data)=>({['c'+id]:{primary_keys:{id:before(id)},data}});
  let before;
  beforeEach(()=>{before=id=>id;});

  it('are put on rows that are fetched again', ()=>{
    const saved = new SavedChanges();
    save(saved,{updated:update(1,{name:'new'}),deleted:{c3:{id:3}}},rows);
    // The new rows have other client side keys.
    const again = saved.apply(rows.map(item=>({...item,_id:'x'+item.id})));
    expect(again).toEqual([{id:1,name:'new',_id:'x1'},{id:2,name:'n2',_id:'x2'}]);
  });

  it('follow a row whose primary key was changed twice', ()=>{
    const saved = new SavedChanges();
    const first = save(saved,{updated:update(1,{id:10})},rows);
    before = ()=>10;
    save(saved,{updated:update(1,{id:11,name:'moved'})},first);
    expect(saved.apply(rows).map(item=>[item.id,item.name])).toEqual([[11,'moved'],[2,'n2'],[3,'n3']]);
  });

  it('keep rows apart that swapped their primary keys', ()=>{
    const saved = new SavedChanges();
    const first = save(saved,{updated:{...update(1,{id:2}),...update(2,{id:1})}},rows);
    saved.add({deleted:{c1:{id:2}}},first.slice(1),['id'],'_id');
    expect(saved.apply(rows).map(item=>[item.id,item.name])).toEqual([[1,'n2'],[3,'n3']]);
  });

  it('ignore a new row that took the primary key of a deleted one', ()=>{
    const saved = new SavedChanges();
    save(saved,{deleted:{c1:{id:1}}},rows);
    saved.add({updated:{n:{primary_keys:{id:1}}}},[{id:1,name:'other',_id:'n'}],['id'],'_id');
    expect(saved.apply(rows).map(item=>item.id)).toEqual([2,3]);
  });

  it('leave nothing after all rows were deleted', ()=>{
    const saved = new SavedChanges();
    expect(save(saved,{delete_all:true,deleted:{c1:{id:1}}},rows)).toEqual([]);
    expect(saved.apply(rows)).toEqual([]);
  });
});

describe('Retained result requests', ()=>{
  let utils;
  beforeEach(()=>{
    utils = new ResultSetUtils({get:jest.fn()}, {}, 42);
    utils.manifest = {...manifest, active:0};
    utils.setEventBus({fireEvent:jest.fn()});
    DownloadUtils.downloadFileStream.mockClear();
  });

  it.each(['csv','json','xml','binary'])('targets the selected set for %s', async format=>{
    if (format==='binary') await utils.saveBinaryResultsToFile('test',1,2);
    else await utils.saveResultsToFile('test',jest.fn(),format);
    const body = JSON.parse(DownloadUtils.downloadFileStream.mock.calls[0][0].options.body);
    expect(body).toMatchObject({execution_id:'run',result_index:0});
  });

  it('updates the column eligibility mode when starting a promoted query', async ()=>{
    utils.isQueryTool = false;
    utils.manifest = null;
    utils.api.post = jest.fn().mockResolvedValue(response({status:true}));
    await utils.startExecution('SELECT 1', null, null, jest.fn(), {isQueryTool:true});
    expect(utils.isQueryTool).toBe(true);
    const [data,columns] = utils.prepareGrid({...grid,colinfo:[{name:'expr',pos:0,is_editable:false}]});
    expect(data.can_edit).toBe(true);
    expect(columns[0].can_edit).toBe(false);
  });

  it.each([null, grid.colinfo])('opens explicit plans even with final columns %j', colinfo=>{
    const explain = jest.fn();
    const explain_results = [{status:'ok',plan:[{Plan:{}}]},{status:'skipped',command_tag:'CREATE TABLE'}];
    utils.queryFinished(response({...grid,colinfo,explain_results}),jest.fn(),explain);
    expect(explain).toHaveBeenCalledWith(explain_results);
    expect(utils.eventBus.fireEvent).toHaveBeenCalledWith(events.FOCUS_PANEL,PANELS.EXPLAIN);
  });

  it('keeps manual EXPLAIN FORMAT JSON compatible', ()=>{
    const explain = jest.fn();
    const plans = [{Plan:{'Node Type':'Result'}}];
    utils.queryFinished(response({...grid,colinfo:[{name:'QUERY PLAN',pos:0}],
      types:[{typname:'json'}],result:[[JSON.stringify(plans)]]}),jest.fn(),explain);
    expect(explain).toHaveBeenCalledWith(plans);
  });

  it('loads windows and Copy All from index zero', async ()=>{
    utils.api.get.mockResolvedValue(response(grid));
    await utils.getWindowRows(1,2500);
    expect(utils.api.get).toHaveBeenCalledWith('/sqleditor.fetch_window?execution_id=run&result_index=0');
  });

  it('ignores reversed page replies within one execution', async ()=>{
    utils.api.get.mockResolvedValue(response(grid));
    const first = utils.getWindowRows(1,10);
    const second = utils.getWindowRows(11,20);
    await expect(first).resolves.toBeNull();
    await expect(second).resolves.toEqual(response(grid));
  });

  it('ignores a poll from a prior run', async ()=>{
    utils.poll = jest.fn().mockResolvedValue(response(grid));
    const success = jest.fn();
    const pending = utils.pollForResult(success,jest.fn(),jest.fn(),null,{});
    utils.executionCount++;
    await pending;
    expect(success).not.toHaveBeenCalled();
    expect(utils.eventBus.fireEvent).not.toHaveBeenCalled();
  });

  it.each([true,false])('emits one ordered status per statement and honors toast setting %s', async enabled=>{
    const success = jest.spyOn(pgAdmin.Browser.notifier,'success');
    utils.setQtPref({query_success_notification:enabled});
    utils.multiResults = true;
    const data = {...grid,...batch,result_sets:[row(2,0),command,row(0)],notifies:[{payload:'ready'}]};
    utils.poll = jest.fn().mockResolvedValueOnce(response({status:'Busy'})).mockResolvedValueOnce(response(data));
    await utils.pollForResult(jest.fn(),jest.fn(),jest.fn(),null,{});
    const calls = utils.eventBus.fireEvent.mock.calls;
    expect(calls.filter(([event])=>event===events.SET_MESSAGE)).toEqual([[events.SET_MESSAGE,
      'Statement 1: SELECT · 1 row returned\nStatement 2: UPDATE · 2 rows affected\nStatement 3: SELECT · 0 rows returned\n',true]]);
    expect(calls.filter(([event])=>event===events.PUSH_NOTICE)).toEqual([[events.PUSH_NOTICE,data.notifies]]);
    expect(success).toHaveBeenCalledTimes(enabled ? 1 : 0);
    if (enabled) expect(success).toHaveBeenCalledWith('3 statements completed · 2 result sets · 1 command');
    success.mockRestore();
  });

  it.each(['Cancel','NotConnected'])('avoids a success toast on %s', async status=>{
    const success = jest.spyOn(pgAdmin.Browser.notifier,'success');
    utils.setQtPref({query_success_notification:true});
    utils.poll = jest.fn().mockResolvedValue(response({status}));
    await utils.pollForResult(jest.fn(),jest.fn(),jest.fn(),null,{});
    expect(success).not.toHaveBeenCalled();
    success.mockRestore();
  });

  it('does not replay SQL on a stale result', async ()=>{
    const error = {response:{status:410}};
    utils.api.get.mockRejectedValue(error);
    await expect(utils.getResultSet(0)).rejects.toBe(error);
    expect(utils.api.get).toHaveBeenCalledTimes(1);
  });
});

describe('Data Output', ()=>{
  let api, bus, changeMode, modal, confirmUnsavedRef, keepTab, preferences;
  const execute = async (payload, sql='SELECT 1; UPDATE t SET v=2; SELECT 0 WHERE false;')=>{
    api.get.mockResolvedValueOnce(response(payload));
    await React.act(async ()=>{await bus.fireEvent(events.EXECUTION_START, sql, {});});
    await waitFor(()=>expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END,true));
    bus.fireEvent.mockClear();
  };
  beforeEach(()=>{
    const listeners = new Map();
    bus = {
      fireEvent: jest.fn((event,...args)=>listeners.get(event)?.(...args)),
      registerListener: (event,fn)=>{
        listeners.set(event,fn);
        return ()=>listeners.delete(event);
      },
      deregisterListener: event=>listeners.delete(event),
    };
    api = Object.assign(jest.fn(), {post:jest.fn().mockResolvedValue(response({status:true})),get:jest.fn().mockResolvedValue(response({}))});
    getApiInstance.mockReturnValue(api);
    Object.values(mockNotifier).forEach(fn=>fn.mockClear());
    modal = {showModal:jest.fn(),confirm:jest.fn()};
    keepTab = jest.fn();
    confirmUnsavedRef = {current:null};
    preferences = {multi_result_sets:true,multi_result_sets_editable:true,prompt_save_data_changes:true};
    const tool = (isQueryTool, key)=>{
      const ctx = {params:{trans_id:42,is_query_tool:isQueryTool},preferences:{sqleditor:preferences},
        modal,confirmUnsavedRef,keepTabInCloseBatch:keepTab};
      return <Theme><QueryToolContext.Provider value={ctx}><QueryToolEventsContext.Provider value={bus}>
        <ResultSet key={key} />
      </QueryToolEventsContext.Provider></QueryToolContext.Provider></Theme>;
    };
    const view = render(tool(true, 0));
    changeMode = enabled=>view.rerender(tool(enabled, 1));
  });

  it.each(['100','500','1000','-1'])('sets limit %s on a command without rerunning SQL', async limit=>{
    await execute({...batch,status:'Success',active_result_index:1,result_sets:[row(0),command]});
    api.post.mockClear();
    await React.act(async ()=>{await bus.fireEvent(events.TRIGGER_SET_LIMIT,limit);});
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.post).toHaveBeenCalledWith('/sqleditor.set_limit',limit);
    expect(bus.fireEvent).not.toHaveBeenCalledWith(events.TRIGGER_EXECUTION);
    expect(screen.getByRole('tabpanel')).toHaveTextContent('UPDATE 2');
  });

  it('opens the Explain panel for a skipped statement without any grid columns', async ()=>{
    const explain_results = [{status:'not_explainable',sql:'NOTIFY t',command_tag:'NOTIFY',statement_index:0}];
    mockOpenTab.mockClear();
    await execute({status:'Success',explain_results,colinfo:null,result:'NOTIFY'},'NOTIFY t');
    const [panel] = mockOpenTab.mock.calls[0];
    expect(panel.id).toBe(PANELS.EXPLAIN);
    expect(panel.content.props.explainResults).toEqual(explain_results);
    expect(panel.content.props.plans).toBeUndefined();
  });

  it('applies the limit immediately only in View Data', async ()=>{
    changeMode(false);
    await React.act(async ()=>{await bus.fireEvent(events.TRIGGER_SET_LIMIT,'500');});
    expect(bus.fireEvent).toHaveBeenCalledWith(events.TRIGGER_EXECUTION);
    bus.fireEvent.mockClear();
    changeMode(true);
    await React.act(async ()=>{await bus.fireEvent(events.TRIGGER_SET_LIMIT,'100');});
    expect(bus.fireEvent).not.toHaveBeenCalledWith(events.TRIGGER_EXECUTION);
  });

  it('serializes limit changes and waits for the last one before executing', async ()=>{
    let first, second;
    api.post.mockReturnValueOnce(new Promise(resolve=>{first=resolve;}))
      .mockReturnValueOnce(new Promise(resolve=>{second=resolve;}));
    api.get.mockResolvedValueOnce(response(grid));
    await React.act(async ()=>{
      bus.fireEvent(events.TRIGGER_SET_LIMIT,'100');
      bus.fireEvent(events.TRIGGER_SET_LIMIT,'500');
      bus.fireEvent(events.EXECUTION_START,'SELECT 1',{});
    });
    expect(api.post).toHaveBeenCalledTimes(1);
    await React.act(async ()=>first(response({status:true})));
    expect(api.post.mock.calls).toEqual([['/sqleditor.set_limit','100'],['/sqleditor.set_limit','500']]);
    await React.act(async ()=>second(response({status:true})));
    await waitFor(()=>expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END,true));
    expect(api.post.mock.calls[2][0]).toMatch(/query_tool_start/);
  });

  it('cancels a query waiting on a limit change', async ()=>{
    let finish;
    api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
    await React.act(async ()=>{
      bus.fireEvent(events.TRIGGER_SET_LIMIT,'100');
      bus.fireEvent(events.EXECUTION_START,'SELECT 1',{});
      await bus.fireEvent(events.TRIGGER_STOP_EXECUTION);
      finish(response({status:true}));
    });
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END);
  });

  it('does not run with the previous limit when the final request fails', async ()=>{
    api.post.mockRejectedValueOnce(new Error('failed'));
    await React.act(async ()=>{
      bus.fireEvent(events.TRIGGER_SET_LIMIT,'100');
      await bus.fireEvent(events.EXECUTION_START,'SELECT 1',{});
    });
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END);
  });

  it('does not execute if promoted during the limit request', async ()=>{
    changeMode(false);
    let finish;
    api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
    await React.act(async ()=>{bus.fireEvent(events.TRIGGER_SET_LIMIT,'100');});
    changeMode(true);
    await React.act(async ()=>finish(response({status:true})));
    expect(bus.fireEvent).not.toHaveBeenCalledWith(events.TRIGGER_EXECUTION);
  });

  it('marks only truncated tabs and scopes the export notice to the selected grid', async ()=>{
    await execute({...grid,...batch,result_sets:[{...row(0,100),rows_truncated:true},command,row(2)]});
    const limited = screen.getByRole('tab',{name:/100\+ rows/});
    expect(screen.queryByText(/Row limit reached/)).toBeNull();
    api.get.mockResolvedValueOnce(response({...grid,rows_truncated:true}));
    fireEvent.click(limited);
    expect(await screen.findByRole('status')).toHaveTextContent(/Exports include only the retained rows/);
    fireEvent.click(screen.getAllByRole('tab')[1]);
    expect(screen.queryByText(/Row limit reached/)).toBeNull();
    fireEvent.click(limited);
    expect(screen.getByRole('status')).toHaveTextContent(/Row limit reached/);
    fireEvent.click(screen.getAllByRole('tab')[2]);
    expect(screen.queryByText(/Row limit reached/)).toBeNull();
  });

  it('shows truncation for a single poll payload without a tab strip', async ()=>{
    await execute({...grid,rows_truncated:true});
    expect(screen.getByRole('status')).toHaveTextContent(/Row limit reached/);
    expect(screen.queryByRole('tablist')).toBeNull();
    await execute({...grid,rows_truncated:false});
    expect(screen.queryByText(/Row limit reached/)).toBeNull();
  });

  it('uses Query Tool permissions after promoting View Data without remounting', async ()=>{
    changeMode(false);
    changeMode(true);
    await execute({...grid,...batch});
    expect(api.post).toHaveBeenCalledWith('/sqleditor.query_tool_start',expect.any(String));
    expect(screen.getAllByRole('tab')).toHaveLength(3);
  });

  it('labels INSERT RETURNING without the PostgreSQL OID or redundant count', async ()=>{
    await execute({...grid,...batch,result_sets:[row(0),{...row(2,5),command_tag:'INSERT 0 5'}]});
    expect(screen.getByRole('tab',{name:'2 · INSERT (5 rows)'})).toBeEnabled();
  });

  it.each([true,false])('preserves transaction checks on paging, multi=%s', async multiple=>{
    const payload = multiple ? batch : {...batch,result_sets:[row(2)]};
    await execute({...grid,...payload});
    const error = {response:{status:503}};
    api.get.mockRejectedValueOnce(error);
    await React.act(async ()=>{bus.fireEvent(events.FETCH_WINDOW,1,10);});
    const call = bus.fireEvent.mock.calls.find(([event])=>event===events.HANDLE_API_ERROR);
    expect(call[1]).toBe(error);
    expect(call[2].checkTransaction).toBe(true);
    if (multiple) expect(call[2].connectionLostCallback).toBeUndefined();
    else expect(call[2].connectionLostCallback).toEqual(expect.any(Function));
  });

  it.each([true,false])('never replays a new query after saving the previous grid, multi=%s', async multiple=>{
    await execute({...grid,result:[[1]]},'SELECT * FROM t');
    await React.act(async ()=>{bus.fireEvent(events.TRIGGER_ADD_ROWS,[[2]],{isNewRow:true});});
    api.post.mockResolvedValueOnce(response({status:true,query_results:[],transaction_status:0}));
    await React.act(async ()=>{await bus.fireEvent(events.TRIGGER_SAVE_DATA);});
    expect(api.post).toHaveBeenCalledWith('/sqleditor.save',expect.any(String));
    await execute({...grid,...(multiple ? batch : {})},multiple ? 'UPDATE t SET v=v+1; SELECT * FROM t; SELECT 1;' : 'SELECT * FROM u');
    api.get.mockResolvedValueOnce(response(grid));
    await React.act(async ()=>{bus.fireEvent(events.FETCH_WINDOW,1,10);});
    expect(bus.fireEvent).not.toHaveBeenCalledWith(events.EXECUTION_START,expect.anything(),expect.anything());
    expect(api.get).toHaveBeenCalledWith(expect.stringContaining('sqleditor.fetch_window'));
  });

  it('shows empty row sets and command tags in one tab list', async ()=>{
    await execute({...grid,...batch});
    expect(screen.getByRole('tab',{name:/UPDATE 2/})).toBeEnabled();
    expect(screen.getByRole('tab',{name:/0 rows/})).toHaveAttribute('aria-selected','true');
    expect(screen.getByText('Locked')).toBeInTheDocument();
    expect(screen.getAllByTestId('grid')).toHaveLength(1);
  });

  it('loads a new set once and restores cached rows', async ()=>{
    await execute({...grid,...batch});
    api.get.mockResolvedValueOnce(response({...grid,result:[[17]]}));
    fireEvent.click(screen.getAllByRole('tab')[0]);
    await screen.findByText('value 17');
    expect(api.get).toHaveBeenCalledWith('/result/42/run/0');
    fireEvent.click(screen.getAllByRole('tab')[2]);
    expect(screen.getByTestId('grid')).toHaveTextContent(/^value$/);
    fireEvent.click(screen.getAllByRole('tab')[0]);
    expect(screen.getByTestId('grid')).toHaveTextContent('value 17');
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.get.mock.calls.filter(([url])=>url.startsWith('/result/'))).toHaveLength(1);
  });

  it.each(['COMMIT;', 'ROLLBACK;'])('preserves active rows after %s', async sql=>{
    await execute({...grid,...batch,result:[[19]]});
    const before = screen.getByTestId('grid');
    await execute({...batch,active_result_index:null,status:'Success',result:sql},sql);
    expect(screen.getByTestId('grid')).toBe(before);
    expect(before).toHaveTextContent('value 19');
    expect(screen.getAllByRole('tab')).toHaveLength(3);
  });

  it('locks a single editable result after transaction control', async ()=>{
    const single = {...batch,result_sets:[row(0)],active_result_index:0};
    await execute({...grid,...single});
    expect(screen.getByText('Editable')).toBeInTheDocument();
    await execute({...single,active_result_index:null,status:'Success'},'COMMIT;');
    expect(screen.getByText('Locked')).toBeInTheDocument();
  });

  it('shows unavailable older sets without hiding commands', async ()=>{
    await execute({...grid,...batch,result_sets_truncated:true,
      result_sets:[{...row(0),available:false},command,row(2)]});
    expect(screen.getByRole('tab',{name:/unavailable/})).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent(/newest/);
  });

  it('selects a trailing command without fetching a cursor', async ()=>{
    await execute({...batch, status:'Success', result:'UPDATE 2', active_result_index:1,
      result_sets:[row(0),command]});
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Statement 2 · UPDATE 2');
    expect(screen.getByText('2 rows affected')).toBeVisible();
    expect(screen.queryByRole('grid')).toBeNull();
    expect(api.get.mock.calls.filter(([url])=>url.startsWith('/result/'))).toHaveLength(0);
    api.get.mockResolvedValueOnce(response({...grid,result:[[31]]}));
    fireEvent.click(screen.getAllByRole('tab')[0]);
    await screen.findByText('value 31');
    expect(api.get).toHaveBeenCalledWith('/result/42/run/0');
    expect(screen.getByText('Locked')).toBeInTheDocument();
  });

  it('keeps the previous grid and blocks row actions on a command', async ()=>{
    await execute({...grid,...batch,result:[[71]]});
    const before = screen.getByRole('grid');
    before.scrollTop = 90;
    api.get.mockClear();
    DownloadUtils.downloadFileStream.mockClear();
    fireEvent.click(screen.getByRole('tab',{name:/UPDATE/}));
    expect(screen.getByText('Statement completed')).toBeVisible();
    expect(screen.getByText('Locked')).not.toBeVisible();
    expect(screen.queryByRole('grid')).toBeNull();
    await React.act(async ()=>{
      for (const event of [events.TRIGGER_SAVE_RESULTS,events.TRIGGER_SAVE_BINARY_DATA,
        events.TRIGGER_GRAPH_VISUALISER,events.COPY_DATA,events.FETCH_WINDOW,events.TRIGGER_SAVE_DATA]) {
        await bus.fireEvent(event);
      }
    });
    expect(DownloadUtils.downloadFileStream).not.toHaveBeenCalled();
    fireEvent.click(screen.getAllByRole('tab')[2]);
    expect(screen.getByRole('grid')).toBe(before);
    expect(before.scrollTop).toBe(90);
    expect(api.get).not.toHaveBeenCalled();
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('renders command-only scripts, distinguishing zero and unknown counts', async ()=>{
    const sets = ['CREATE TABLE','INSERT 0 1','DELETE 0','NOTIFY'].map((command_tag,index)=>({
      ...command,index,command_tag,rows_affected:[null,1,0,null][index],
    }));
    await execute({...batch,status:'Success',active_result_index:3,result_sets:sets});
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Statement 4 · NOTIFY');
    expect(screen.queryByText(/row.*affected/)).toBeNull();
    fireEvent.click(screen.getAllByRole('tab')[1]);
    expect(screen.getByText('1 row affected')).toBeVisible();
    fireEvent.click(screen.getAllByRole('tab')[2]);
    expect(screen.getByText('0 rows affected')).toBeVisible();
    fireEvent.click(screen.getAllByRole('tab')[0]);
    expect(screen.getByRole('tabpanel')).toHaveTextContent('CREATE TABLE');
    expect(screen.queryByRole('grid')).toBeNull();
  });

  it('ignores a late response after a command was selected', async ()=>{
    await execute({...grid,...batch,result:[[20]]});
    let finish;
    api.get.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
    fireEvent.click(screen.getAllByRole('tab')[0]);
    fireEvent.click(screen.getAllByRole('tab')[1]);
    await React.act(async ()=>finish(response({...grid,result:[[7]]})));
    expect(screen.getByRole('tabpanel')).toHaveTextContent('UPDATE 2');
    fireEvent.click(screen.getAllByRole('tab')[2]);
    expect(screen.getByRole('grid')).toHaveTextContent('value 20');
  });

  it('keeps 26 tabs, one grid and the three most recently visited windows', async ()=>{
    const sets = Array.from({length:26},(_,i)=>row(i));
    await execute({...grid,...batch,result_sets:sets,active_result_index:25,result:[[25]]});
    const tabs = screen.getAllByRole('tab');
    expect(tabs).toHaveLength(26);
    api.get.mockClear();
    for (const i of [0,1,0,2,1,25]) {
      api.get.mockImplementation(async url=>response({...grid,result:[[Number(url.split('/').pop())]]}));
      fireEvent.click(tabs[i]);
      await screen.findByText('value '+i);
      expect(screen.getAllByTestId('grid')).toHaveLength(1);
    }
    expect(api.get.mock.calls.map(([url])=>url)).toEqual([0,1,2,25].map(i=>'/result/42/run/'+i));
  });

  it('ignores a slow tab response after selecting another result', async ()=>{
    await execute({...grid,...batch,result_sets:[row(0),row(1),row(2)]});
    let finish;
    api.get.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
    fireEvent.click(screen.getAllByRole('tab')[0]);
    api.get.mockResolvedValueOnce(response({...grid,result:[[24]]}));
    fireEvent.click(screen.getAllByRole('tab')[1]);
    await screen.findByText('value 24');
    await React.act(async ()=>finish(response({...grid,result:[[7]]})));
    expect(screen.getByTestId('grid')).toHaveTextContent('value 24');
  });

  it('restores a previously loaded window and its scroll position', async ()=>{
    await execute({...grid,...batch,result:[[10]]});
    api.get.mockResolvedValueOnce(response({...grid,result:[[20]]}));
    await React.act(async ()=>{bus.fireEvent(events.FETCH_WINDOW,2,2);});
    await screen.findByText('value 20');
    screen.getByRole('grid').scrollTop = 80;
    api.get.mockResolvedValueOnce(response({...grid,result:[[30]]}));
    fireEvent.click(screen.getAllByRole('tab')[0]);
    await screen.findByText('value 30');
    fireEvent.click(screen.getAllByRole('tab')[2]);
    expect(screen.getByRole('grid')).toHaveTextContent('value 20');
    expect(screen.getByRole('grid').scrollTop).toBe(80);
  });

  it('disables an expired result without replacing the active rows', async ()=>{
    await execute({...grid,...batch,result:[[44]]});
    api.get.mockRejectedValueOnce({response:{status:410}});
    fireEvent.click(screen.getAllByRole('tab')[0]);
    expect(await screen.findByRole('tab',{name:/unavailable/})).toBeDisabled();
    expect(screen.getByTestId('grid')).toHaveTextContent('value 44');
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('does not confuse provisional start permissions with poll permissions', async ()=>{
    api.post.mockResolvedValueOnce(response({status:true,can_edit:false}));
    await execute({...grid,...batch,result_sets:[command,row(2)]});
    expect(screen.getByText('Editable')).toBeInTheDocument();
    await execute({...grid,can_edit:false});
    expect(screen.getByText('Locked')).toBeInTheDocument();
  });

  describe('editing several result sets', ()=>{
    const editable = value=>({...grid,can_edit:true,can_insert:true,result:[[value]]});
    const tabs = ()=>screen.getAllByRole('tab');
    const edit = value=>fireEvent.change(screen.getByLabelText('edit first row'),{target:{value}});
    const shown = ()=>screen.getByTestId('grid').dataset.values;
    const open = async (position, value)=>{
      api.get.mockResolvedValueOnce(response(editable(value)));
      fireEvent.click(tabs()[position]);
      await screen.findByText('value '+value);
    };
    const saved = (changes={})=>response({status:true,query_results:[],transaction_status:0,...changes});
    const saves = ()=>api.post.mock.calls.filter(([url])=>url.startsWith('/sqleditor.save')).map(([,body])=>JSON.parse(body));
    const starts = ()=>api.post.mock.calls.filter(([url])=>url.startsWith('/sqleditor.query_tool_start'));
    // Does not wait for the event to be handled, as that may need an answer.
    const fire = (...args)=>React.act(async ()=>{
      bus.fireEvent(...args);
      await new Promise(resolve=>{setTimeout(resolve,5);});
    });
    const dialog = ()=>{
      const [,content,options] = modal.showModal.mock.calls.at(-1);
      return {...content(jest.fn()).props,cancel:options.onClose};
    };
    const answer = async fn=>{await React.act(async ()=>{await fn();});};
    const start = async (sets=[row(0),command,row(2)])=>{
      await execute({...editable(20),...batch,result_sets:sets,active_result_index:sets.at(-1).index});
      api.post.mockClear();
    };
    // Unsaved changes in both of the result sets, with the first one shown.
    const editBoth = async ()=>{
      await start();
      edit(21);
      await open(0,10);
      edit(11);
    };

    // ModalProvider calls the OK callback and then closes the dialog,
    // which also invokes the cancellation callback.
    const confirmDiscard = async ()=>{
      const [,,ok,close] = modal.confirm.mock.calls.at(-1);
      await React.act(async ()=>{
        ok();
        close();
      });
      expect(bus.fireEvent).not.toHaveBeenCalledWith(events.EXECUTION_END);
    };

    it('keeps the unsaved changes of each result set and marks their tabs', async ()=>{
      await editBoth();
      expect(shown()).toBe('11');
      expect(tabs().map(tab=>tab.textContent.endsWith(' *'))).toEqual([true,false,true]);
      fireEvent.click(tabs()[1]);
      fireEvent.click(tabs()[2]);
      expect(shown()).toBe('21');
      fireEvent.click(tabs()[0]);
      expect(shown()).toBe('11');
      expect(api.get.mock.calls.filter(([url])=>url.startsWith('/result/'))).toHaveLength(1);
    });

    it('never drops unsaved changes however many tabs are opened', async ()=>{
      await start(Array.from({length:8},(_,i)=>row(i)));
      edit(99);
      for (const i of [0,1,2,3,4,5]) await open(i,i);
      api.get.mockClear();
      fireEvent.click(tabs()[7]);
      expect(shown()).toBe('99');
      expect(api.get).not.toHaveBeenCalled();
    });

    it('saves only the shown result set, to its own ids', async ()=>{
      await editBoth();
      api.post.mockResolvedValueOnce(saved({query_results:[{status:true,row_added:null}]}));
      await fire(events.TRIGGER_SAVE_DATA);
      expect(saves()).toHaveLength(1);
      expect(saves()[0]).toMatchObject({execution_id:'run',result_index:0});
      expect(Object.values(saves()[0].updated)).toEqual([{err:false,data:{value:11},primary_keys:{value:10}}]);
      expect(tabs().map(tab=>tab.textContent.endsWith(' *'))).toEqual([false,false,true]);
      expect(mockNotifier.success).toHaveBeenCalledTimes(1);
    });

    it('shows the values the server saved, also on another page, without running the script', async ()=>{
      await start();
      edit(21);
      const clientPK = '0';
      api.post.mockResolvedValueOnce(saved({query_results:[{status:true,row_added:{[clientPK]:{value:22}}}]}));
      await fire(events.TRIGGER_SAVE_DATA);
      expect(shown()).toBe('22');
      api.get.mockResolvedValueOnce(response({...grid,result:[[20],[30]]}));
      await fire(events.FETCH_WINDOW,1,10);
      expect(shown()).toBe('22,30');
      expect(starts()).toHaveLength(0);
      expect(bus.fireEvent).not.toHaveBeenCalledWith(events.EXECUTION_START,expect.anything(),expect.anything());
    });

    it('adds and deletes rows in the shown result set only', async ()=>{
      await start();
      await open(0,10);
      await fire(events.TRIGGER_ADD_ROWS,[[5]],{isNewRow:true});
      expect(shown()).toBe('5,10');
      fireEvent.click(tabs()[2]);
      expect(shown()).toBe('20');
      fireEvent.click(screen.getByLabelText('select first row'));
      await fire(events.TRIGGER_DELETE_ROWS);
      api.post.mockResolvedValueOnce(saved());
      await fire(events.TRIGGER_SAVE_DATA);
      expect(saves()[0]).toMatchObject({result_index:2,added:{},updated:{}});
      expect(Object.values(saves()[0].deleted)).toEqual([{value:20}]);
      expect(shown()).toBe('');
      fireEvent.click(tabs()[0]);
      expect(shown()).toBe('5,10');
    });

    it.each(['UPDATE t SET v=1;','COMMIT;','ROLLBACK;'])('keeps everything if %s is cancelled', async sql=>{
      await editBoth();
      await fire(events.EXECUTION_START,sql,{external:true});
      expect(modal.showModal).toHaveBeenCalledTimes(1);
      expect(starts()).toHaveLength(0);
      await answer(dialog().cancel);
      expect(starts()).toHaveLength(0);
      expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END);
      fireEvent.click(tabs()[2]);
      expect(shown()).toBe('21');
    });

    it('saves all the result sets before running a script', async ()=>{
      await editBoth();
      api.post.mockResolvedValueOnce(saved()).mockResolvedValueOnce(saved());
      api.get.mockResolvedValueOnce(response(editable(1)));
      await fire(events.EXECUTION_START,'SELECT 1',{});
      await answer(dialog().onSave);
      await waitFor(()=>expect(starts()).toHaveLength(1));
      expect(saves().map(body=>body.result_index)).toEqual([0,2]);
      expect(api.post.mock.calls.map(([url])=>url).at(-1)).toMatch(/query_tool_start/);
    });

    it('cancels the queued script while Save finishes both results', async ()=>{
      await editBoth();
      let finish;
      api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}))
        .mockResolvedValueOnce(saved());
      await fire(events.EXECUTION_START,'SELECT 1',{});
      let saving;
      await React.act(async ()=>{saving = dialog().onSave();});
      expect(saves()).toHaveLength(1);
      await fire(events.TRIGGER_STOP_EXECUTION);
      expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END);
      await React.act(async ()=>{
        finish(saved());
        await saving;
      });
      expect(saves().map(body=>body.result_index)).toEqual([0,2]);
      expect(api.post).toHaveBeenCalledTimes(2);
      expect(starts()).toHaveLength(0);
      expect(tabs().some(tab=>tab.textContent.endsWith(' *'))).toBe(false);
      await execute(editable(40),'SELECT 40');
      expect(starts()).toHaveLength(1);
    });

    it('does not run the script if a result set could not be saved', async ()=>{
      await editBoth();
      api.post.mockResolvedValueOnce(saved()).mockResolvedValueOnce(response({status:false,result:'row is gone',query_results:[],transaction_status:0}));
      await fire(events.EXECUTION_START,'SELECT 1',{});
      await answer(dialog().onSave);
      expect(starts()).toHaveLength(0);
      expect(mockNotifier.errorText).toHaveBeenCalledWith('Result 3: row is gone',20000);
      expect(tabs().map(tab=>tab.textContent.endsWith(' *'))).toEqual([false,false,true]);
    });

    it('discards all changes and locks every result set after COMMIT', async ()=>{
      await editBoth();
      api.get.mockResolvedValueOnce(response({...batch,active_result_index:null,status:'Success',result:'COMMIT'}));
      await fire(events.EXECUTION_START,'COMMIT;',{external:true});
      await answer(dialog().onDontSave);
      await waitFor(()=>expect(screen.getByText('Locked')).toBeInTheDocument());
      expect(shown()).toBe('10');
      fireEvent.click(tabs()[2]);
      expect(shown()).toBe('20');
      expect(screen.getByText('Locked')).toBeInTheDocument();
      expect(screen.queryByText(/ \*$/)).toBeNull();
      edit(5);
      expect(shown()).toBe('20');
    });

    it.each(['COMMIT;','ROLLBACK;'])('shows the rows without the discarded changes after %s', async sql=>{
      await start([row(0)]);
      edit(21);
      api.get.mockResolvedValueOnce(response({...batch,result_sets:[row(0)],active_result_index:null,status:'Success',result:sql}));
      await fire(events.EXECUTION_START,sql,{external:true});
      await confirmDiscard();
      await waitFor(()=>expect(screen.getByText('Locked')).toBeInTheDocument());
      expect(shown()).toBe('20');
    });

    it('drops the changes made to any result set while COMMIT runs', async ()=>{
      await start();
      let finish;
      api.get.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
      await fire(events.EXECUTION_START,'COMMIT;',{external:true});
      edit(21);
      expect(shown()).toBe('21');
      await React.act(async ()=>finish(response({...batch,active_result_index:null,status:'Success',result:'COMMIT'})));
      await waitFor(()=>expect(screen.getByText('Locked')).toBeInTheDocument());
      expect(shown()).toBe('20');
      expect(screen.queryByText(/ \*$/)).toBeNull();
    });

    it('keeps saved changes after COMMIT', async ()=>{
      await start([row(0)]);
      edit(21);
      api.post.mockResolvedValueOnce(saved());
      await fire(events.TRIGGER_SAVE_DATA);
      api.get.mockResolvedValueOnce(response({...batch,result_sets:[row(0)],active_result_index:null,status:'Success',result:'COMMIT'}));
      await fire(events.EXECUTION_START,'COMMIT;',{external:true});
      await waitFor(()=>expect(screen.getByText('Locked')).toBeInTheDocument());
      expect(shown()).toBe('21');
    });

    it('keeps the values of an expired result set but does not save them again', async ()=>{
      await editBoth();
      api.post.mockRejectedValueOnce({response:{status:410,data:{info:'RESULT_SET_GONE'}}});
      await fire(events.TRIGGER_SAVE_DATA);
      expect(mockNotifier.errorText).toHaveBeenCalledWith(expect.stringMatching(/expired/),20000);
      expect(shown()).toBe('11');
      expect(screen.getByText('Locked')).toBeInTheDocument();
      await fire(events.TRIGGER_SAVE_DATA);
      expect(saves()).toHaveLength(1);
      fireEvent.click(tabs()[2]);
      fireEvent.click(tabs()[0]);
      expect(shown()).toBe('11');
      expect(tabs()[0]).toHaveTextContent('*');
    });

    it('keeps unsaved changes if a page has expired', async ()=>{
      await editBoth();
      fireEvent.click(tabs()[2]);
      api.get.mockRejectedValueOnce({response:{status:410}});
      await fire(events.FETCH_WINDOW,1,10);
      await answer(modal.confirm.mock.calls[0][2]);
      expect(shown()).toBe('21');
      fireEvent.click(tabs()[0]);
      expect(shown()).toBe('11');
    });

    it('stays usable if the user does not reconnect while saving', async ()=>{
      await editBoth();
      api.post.mockRejectedValueOnce({response:{status:503,data:{info:'CONNECTION_LOST'}}});
      await fire(events.TRIGGER_SAVE_DATA);
      const [,,options] = bus.fireEvent.mock.calls.find(([event])=>event===events.HANDLE_API_ERROR);
      await answer(options.cancelCallback);
      expect(shown()).toBe('11');
      fireEvent.click(tabs()[2]);
      expect(shown()).toBe('21');
    });

    it('scopes saves for one grid following a command', async ()=>{
      await start([command,row(2)]);
      edit(21);
      api.post.mockResolvedValueOnce(saved());
      await fire(events.TRIGGER_SAVE_DATA);
      expect(saves()[0]).toMatchObject({execution_id:'run',result_index:2});
    });

    it('cancels the query waiting after Discard without cancelling the save', async ()=>{
      await start([row(0)]);
      edit(21);
      let finish;
      api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
      await fire(events.TRIGGER_SAVE_DATA);
      await fire(events.EXECUTION_START,'SELECT 30',{});
      await confirmDiscard();
      await fire(events.TRIGGER_STOP_EXECUTION);
      expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END);
      await React.act(async ()=>finish(saved({query_results:[{status:true,sql:'UPDATE t'}]})));
      expect(bus.fireEvent).toHaveBeenCalledWith(events.PUSH_HISTORY,expect.objectContaining({query:'UPDATE t'}));
      expect(api.post).toHaveBeenCalledTimes(1);
      await execute(editable(40),'SELECT 40');
      expect(starts()).toHaveLength(1);
      expect(shown()).toBe('40');
    });

    it('records an in-flight save before executing after Discard', async ()=>{
      await start([row(0)]);
      edit(21);
      let finish;
      api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
      await fire(events.TRIGGER_SAVE_DATA);
      api.get.mockResolvedValueOnce(response(editable(30)));
      await fire(events.EXECUTION_START,'SELECT 30',{});
      await confirmDiscard();
      expect(starts()).toHaveLength(0);
      const sql = 'UPDATE t SET value=21';
      await React.act(async ()=>finish(saved({
        query_results:[{status:true,sql,result:'UPDATE 1',rows_affected:1}],
        transaction_status:2,
      })));
      await waitFor(()=>expect(shown()).toBe('30'));
      expect(starts()).toHaveLength(1);
      expect(bus.fireEvent).toHaveBeenCalledWith(events.PUSH_HISTORY,expect.objectContaining({
        query:sql,message:'UPDATE 1',status:true,
      }));
      expect(bus.fireEvent).toHaveBeenCalledWith(events.SET_CONNECTION_STATUS,2);
    });

    it('does not overlay a late save on a replacement execution', async ()=>{
      await start([command,row(2)]);
      edit(21);
      let finish;
      api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
      await fire(events.TRIGGER_SAVE_DATA);
      api.get.mockResolvedValueOnce(response({...editable(20),...batch,execution_id:'next'}));
      await fire(events.EXECUTION_START,'SELECT 1; SELECT 20',{});
      await confirmDiscard();
      await React.act(async ()=>finish(saved()));
      await waitFor(()=>expect(bus.fireEvent).toHaveBeenCalledWith(events.EXECUTION_END,true));
      api.get.mockResolvedValueOnce(response(editable(20)));
      await fire(events.FETCH_WINDOW,1,10);
      expect(shown()).toBe('20');
    });

    it('unlocks saving after cancelling a replacement password prompt', async ()=>{
      await start();
      edit(21);
      const challenge = {response:{status:428,data:{result:{}}}};
      api.post.mockRejectedValueOnce(challenge);
      api.mockRejectedValueOnce(challenge);
      await fire(events.TRIGGER_SAVE_DATA);
      await React.act(async ()=>{dialog().onOK(new FormData());});
      expect(modal.showModal).toHaveBeenCalledTimes(2);
      await answer(dialog().cancel);
      api.post.mockResolvedValueOnce(saved());
      await fire(events.TRIGGER_SAVE_DATA);
      expect(saves()).toHaveLength(2);
    });

    it('unlocks saving when the retry after accepting a password fails', async ()=>{
      await start();
      edit(21);
      const error = {response:{status:500,data:{}}};
      api.post.mockRejectedValueOnce({response:{status:428,data:{result:{}}}})
        .mockRejectedValueOnce(error);
      api.mockResolvedValueOnce(response({}));
      await fire(events.TRIGGER_SAVE_DATA);
      await React.act(async ()=>{dialog().onOK(new FormData());});
      expect(bus.fireEvent).toHaveBeenCalledWith(events.HANDLE_API_ERROR,error,{checkTransaction:true});
      api.post.mockResolvedValueOnce(saved());
      await fire(events.TRIGGER_SAVE_DATA);
      expect(saves()).toHaveLength(3);
    });

    it('waits for the retry when Continue also closes the reconnect dialog', async ()=>{
      await start();
      edit(21);
      let finish;
      api.post.mockRejectedValueOnce({response:{status:503,data:{info:'CONNECTION_LOST'}}})
        .mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
      await fire(events.TRIGGER_SAVE_DATA);
      const [,,options] = bus.fireEvent.mock.calls.find(([event])=>event===events.HANDLE_API_ERROR);
      await React.act(async ()=>{
        options.connectionLostCallback();
        options.cancelCallback();
      });
      await React.act(async ()=>finish(saved({query_results:[{status:true,row_added:{0:{value:22}}}]})));
      expect(shown()).toBe('22');
    });

    it('keeps a single dirty result open on cancelled reconnect during close', async ()=>{
      await start([row(0)]);
      edit(21);
      await fire(events.WARN_SAVE_DATA_CLOSE);
      api.post.mockRejectedValueOnce({response:{status:503,data:{info:'CONNECTION_LOST'}}});
      await React.act(async ()=>{dialog().onSave();});
      const [,,options] = bus.fireEvent.mock.calls.find(([event])=>event===events.HANDLE_API_ERROR);
      await answer(options.cancelCallback);
      expect(keepTab).toHaveBeenCalled();
      expect(bus.fireEvent).not.toHaveBeenCalledWith(events.WARN_SAVE_TEXT_CLOSE);
      expect(shown()).toBe('21');
    });

    it('restores saved inserts only on the page where they were added', async ()=>{
      await start();
      await fire(events.TRIGGER_ADD_ROWS,[[5]],{isNewRow:true});
      api.post.mockResolvedValueOnce(saved());
      await fire(events.TRIGGER_SAVE_DATA);
      api.get.mockResolvedValueOnce(response({...grid,result:[[30]]}));
      await fire(events.FETCH_WINDOW,11,20);
      expect(shown()).toBe('30');
      api.get.mockResolvedValueOnce(response({...grid,result:[[20]]}));
      await fire(events.FETCH_WINDOW,1,10);
      expect(shown()).toBe('5,20');
    });

    it('ignores a pending tab response once saving starts', async ()=>{
      await start();
      edit(21);
      let fetched, finish;
      api.get.mockReturnValueOnce(new Promise(resolve=>{fetched=resolve;}));
      fireEvent.click(tabs()[0]);
      api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
      await fire(events.TRIGGER_SAVE_DATA);
      await React.act(async ()=>fetched(response(editable(10))));
      expect(shown()).toBe('21');
      await React.act(async ()=>finish(saved()));
      expect(saves()[0].result_index).toBe(2);
      await open(0,10);
      fireEvent.click(tabs()[2]);
      expect(shown()).toBe('21');
    });

    it('blocks tabs, edits and scripts while saving', async ()=>{
      await editBoth();
      let finish;
      api.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
      await React.act(async ()=>{bus.fireEvent(events.TRIGGER_SAVE_DATA);});
      fireEvent.click(tabs()[2]);
      edit(12);
      await fire(events.TRIGGER_SAVE_DATA);
      await fire(events.EXECUTION_START,'SELECT 1',{});
      expect(shown()).toBe('11');
      expect(starts()).toHaveLength(0);
      expect(saves()).toHaveLength(1);
      await React.act(async ()=>finish(saved()));
      fireEvent.click(tabs()[2]);
      expect(shown()).toBe('21');
    });

    it('asks about hidden result sets on close, and stays open if saving fails', async ()=>{
      await start();
      edit(21);
      await open(0,10);
      await fire(events.WARN_SAVE_DATA_CLOSE);
      expect(bus.fireEvent).not.toHaveBeenCalledWith(events.WARN_SAVE_TEXT_CLOSE);
      api.post.mockResolvedValueOnce(response({status:false,result:'no',query_results:[],transaction_status:0}));
      await answer(dialog().onSave);
      expect(keepTab).toHaveBeenCalled();
      expect(bus.fireEvent).not.toHaveBeenCalledWith(events.WARN_SAVE_TEXT_CLOSE);
      api.post.mockResolvedValueOnce(saved());
      await answer(dialog().onSave);
      expect(bus.fireEvent).toHaveBeenCalledWith(events.WARN_SAVE_TEXT_CLOSE);
    });

    it('asks before the connection is changed', async ()=>{
      await start();
      await expect(confirmUnsavedRef.current()).resolves.toBe(true);
      expect(modal.showModal).not.toHaveBeenCalled();
      edit(21);
      const pending = confirmUnsavedRef.current();
      await answer(dialog().cancel);
      await expect(pending).resolves.toBe(false);
      expect(shown()).toBe('21');
    });

    it('is off with the preference', async ()=>{
      preferences.multi_result_sets_editable = false;
      await start();
      expect(screen.getByText('Locked')).toBeInTheDocument();
      edit(21);
      expect(shown()).toBe('20');
    });

    it('leaves a single result as it was: no ids, and the old question', async ()=>{
      preferences.multi_result_sets_editable = false;
      await execute({...editable(20),...batch,result_sets:[row(0)],active_result_index:0});
      api.post.mockClear();
      edit(21);
      await fire(events.EXECUTION_START,'SELECT 1',{});
      expect(modal.confirm).toHaveBeenCalledTimes(1);
      expect(modal.showModal).not.toHaveBeenCalled();
      api.post.mockResolvedValueOnce(saved());
      await fire(events.TRIGGER_SAVE_DATA);
      expect(saves()[0]).not.toHaveProperty('execution_id');
    });
  });

  it('does not show a selector on a legacy response', async ()=>{
    await execute(grid);
    expect(screen.queryByRole('tablist')).toBeNull();
  });
});
