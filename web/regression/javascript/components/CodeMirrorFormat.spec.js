/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act, fireEvent, render } from '@testing-library/react';
import { withTheme } from '../fake_theme';
import CodeMirror from 'sources/components/ReactCodeMirror';
import pgAdmin from '../fake_pgadmin';
import usePreferences from '../../../pgadmin/preferences/static/js/store';

describe('CodeMirror SQL format', ()=>{
  const ThemedCM = withTheme(CodeMirror);
  const sql = 'select a from t1;\nselect b from t2;';
  let editor;

  // Presses the shortcut; the formatter is still loading when this returns.
  const pressFormat = ()=>fireEvent.keyDown(editor.contentDOM, {key: 'k', keyCode: 75, ctrlKey: true});
  const loaded = ()=>act(async ()=>{
    await import('sources/components/ReactCodeMirror/formatSQL');
  });

  beforeEach(()=>{
    const prefs = {
      format_sql: {alt: false, shift: false, control: true, key: {char: 'k', key_code: 75}},
      keyword_case: 'upper', identifier_case: 'preserve', function_case: 'preserve', data_type_case: 'preserve',
      logical_operator_new_line: 'before', expression_width: 50, lines_between_queries: 1, tab_size: 4,
    };
    usePreferences.setState({
      version: 1, data: Object.entries(prefs).map(([name, value])=>({module: 'editor', name, value})),
    });
    render(<ThemedCM value={sql} currEditor={(obj)=>{editor = obj;}} />);
    editor.dispatch({selection: {anchor: 0, head: 17}});
  });

  it('formats only the selected text', async ()=>{
    pressFormat();
    await loaded();
    expect(editor.getValue()).toMatch(/^SELECT\n[^]*;\nselect b from t2;$/);
  });

  it('tells the user when the formatter cannot be loaded', async ()=>{
    jest.resetModules();
    jest.doMock('sources/components/ReactCodeMirror/formatSQL', ()=>{ throw new Error('ChunkLoadError'); });
    const error = jest.spyOn(pgAdmin.Browser.notifier, 'error').mockReturnValue();
    pressFormat();
    await act(async ()=>{/* let the import fail */});
    expect(error).toHaveBeenCalledWith('Failed to load the SQL formatter.');
    expect(editor.getValue()).toBe(sql);
    jest.dontMock('sources/components/ReactCodeMirror/formatSQL');
  });

  it.each([
    ['another selection', {selection: {anchor: 20}}],
    ['an edit', {changes: {from: sql.length, insert: '\n'}}],
  ])('does nothing after %s while the formatter is loading', async (_desc, change)=>{
    pressFormat();
    editor.dispatch(change);
    const before = editor.getValue();
    await loaded();
    expect(editor.getValue()).toBe(before);
  });
});
