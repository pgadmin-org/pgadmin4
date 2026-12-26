/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', ()=>({
  QueryToolContext: require('react').createContext(null),
  QueryToolEventsContext: require('react').createContext(null),
}));
jest.mock('../../../pgadmin/preferences/static/js/store', ()=>jest.fn());
jest.mock('../../../pgadmin/settings/static/ApplicationStateProvider', ()=>({useApplicationState: jest.fn()}));

import {EditorState} from '@codemirror/state';
import CustomEditorView from 'sources/components/ReactCodeMirror/CustomEditorView';
import {errorMakerField, errorMarkerEffect} from 'sources/components/ReactCodeMirror/extensions/errorMarker';
import {highlightError, getExecutionSql} from '../../../pgadmin/tools/sqleditor/static/js/components/sections/Query';

const stateFor = (doc,selection)=>EditorState.create({doc,selection,extensions:[errorMakerField]});

describe('CodeMirror SQL error ranges', ()=>{
  it.each([[0,0],[2,1]])('ignores empty and reversed effects %s..%s', (from,to)=>{
    const state = stateFor('abc');
    const next = state.update({effects:errorMarkerEffect.of({from,to})}).state;
    expect(next.field(errorMakerField).size).toBe(0);
  });

  it('clamps a mark to the document and clears it', ()=>{
    const view = {state:stateFor('abc'),dispatch(spec){this.state=this.state.update(spec).state;}};
    CustomEditorView.prototype.setErrorMark.call(view,{line:1,pos:-3},{line:1,pos:56});
    const range = view.state.field(errorMakerField).iter();
    expect([range.from,range.to]).toEqual([0,3]);
    CustomEditorView.prototype.removeErrorMark.call(view);
    expect(view.state.field(errorMakerField).size).toBe(0);
  });

  it.each([[0,1,0,2],[1,2,0,1],[1,1,3,3],[1,1,2,1],[1,1,-1,-3],[1,1,5,9]])(
    'rejects invalid line or collapsed span %s %s %s %s',(a,b,start,end)=>{
      const view = {state:stateFor('abc'),dispatch:jest.fn()};
      CustomEditorView.prototype.setErrorMark.call(view,{line:a,pos:start},{line:b,pos:end});
      expect(view.dispatch).not.toHaveBeenCalled();
    });
});

describe('SQL error highlighting', ()=>{
  const editor = (text,selection)=>{
    const state = stateFor(text,selection);
    return {state,getSelection:()=>state.sliceDoc(state.selection.main.from,state.selection.main.to),
      getLine:n=>state.doc.line(n).text,removeErrorMark:jest.fn(),setErrorMark:jest.fn(),
      focus:jest.fn(),setCursor:jest.fn()};
  };
  const error = (line,char,data)=>({errormsg:'LINE '+line+': syntax error\nCharacter: '+char,data});

  it('counts newlines in a backwards multiline selection', ()=>{
    const cm = editor('before\n  SELECT\nBAD SQL\nafter',{anchor:23,head:9});
    highlightError(cm,error(2,8));
    expect(cm.setErrorMark).toHaveBeenCalledWith({line:3,pos:0},{line:3,pos:3});
  });

  it('uses the selection start column and limits the mark to selected text', ()=>{
    const cm = editor('prefix BADsuffix',{anchor:10,head:7});
    highlightError(cm,error(1,1));
    expect(cm.setErrorMark).toHaveBeenCalledWith({line:1,pos:7},{line:1,pos:10});
  });

  it('subtracts the legacy wrapper using the full selected query length', ()=>{
    const cm = editor('x\nSELECT\nBAD SQL',{anchor:2,head:16});
    highlightError(cm,error(2,18,{explain_query_length:24}));
    expect(cm.setCursor).toHaveBeenCalledWith(3,3);
  });

  it('offsets an explained statement within a script', ()=>{
    const cm = editor('SELECT 1;\nSELECT\nBAD SQL;');
    highlightError(cm,error(2,18,{statement_start_line:2,explain_prefix_length:10}));
    expect(cm.setCursor).toHaveBeenCalledWith(3,3);
  });

  it.each([{statement_start_col:10},{statement_start:10}])('handles two statements on one line with %j', metadata=>{
    const cm = editor('SELECT 1; BAD SQL');
    highlightError(cm,error(1,11,{statement_start_line:1,explain_prefix_length:10,...metadata}));
    expect(cm.setErrorMark).toHaveBeenCalledWith({line:1,pos:10},{line:1,pos:13});
  });

  it('converts PostgreSQL character offsets past non-BMP characters inside a selection', ()=>{
    const cm = editor('xx SELECT 😀; BAD SQL',{anchor:3,head:21});
    highlightError(cm,error(1,6,{statement_start:10,statement_start_line:1,explain_prefix_length:5}));
    expect(cm.setErrorMark).toHaveBeenCalledWith({line:1,pos:14},{line:1,pos:17});
  });

  it('uses trimmed cursor statement boundaries', ()=>{
    const cm = editor('SELECT 1;\n  BAD SQL',{anchor:16});
    cm.getQueryAt = ()=>({from:9,to:19,value:'BAD SQL'});
    highlightError(cm,error(1,1),true);
    expect(cm.setCursor).toHaveBeenCalledWith(2,5);
  });

  it.each([[0,2],[30,3],[1,20],[2,5],[1,4]])('skips invalid LINE %s Character %s', (line,char)=>{
    const cm = editor('BAD \n');
    highlightError(cm,error(line,char));
    expect(cm.removeErrorMark).toHaveBeenCalled();
    expect(cm.setErrorMark).not.toHaveBeenCalled();
    expect(cm.focus).not.toHaveBeenCalled();
  });
});

describe('Explain SQL scope', ()=>{
  const editor = {
    getSelection: ()=>'',
    getValue: ()=>'SELECT 1; SELECT 2;',
    getQueryAt: ()=>({value:'SELECT 2;'}),
    state: {selection:{main:{head:15}}},
  };
  it.each([true,false])('explains the whole script only in multi-result mode, analyze=%s', analyze=>{
    const explainObject = {analyze};
    expect(getExecutionSql(editor,{explainObject,multiResults:true})).toBe(editor.getValue());
    expect(getExecutionSql(editor,{explainObject,multiResults:false})).toBe('SELECT 2;');
  });
  it.each([true,false])('gives selection priority, multi=%s', multiResults=>{
    const selected = {...editor,getSelection:()=>'SELECT 1'};
    expect(getExecutionSql(selected,{explainObject:{},multiResults})).toBe('SELECT 1');
  });
  it('preserves Execute Query at cursor for whitespace selections', ()=>{
    const empty = {...editor,getSelection:()=>'  \n  '};
    expect(getExecutionSql(empty,{executeCursor:true,multiResults:true})).toBe('SELECT 2;');
  });
});
