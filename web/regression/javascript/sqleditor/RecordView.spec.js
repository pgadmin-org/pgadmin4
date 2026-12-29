/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', () => {
  const React = require('react');
  return {
    QueryToolContext: React.createContext(null),
    QueryToolConnectionContext: React.createContext(null),
    QueryToolEventsContext: React.createContext(null),
  };
});

jest.mock('../../../pgadmin/static/js/components/ReactCodeMirror', () => ({
  __esModule: true,
  default: ({ value }) => value,
}));

jest.mock('../../../pgadmin/static/js/components/JsonEditor', () => ({
  __esModule: true,
  default: () => null,
}));

import { render, screen, fireEvent, act } from '@testing-library/react';
import { withTheme } from '../fake_theme';
import { RecordView, formatRecordValue, MAX_VALUE_LENGTH } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/RecordView';

const columns = [
  {key: 'id', display_name: 'id', display_type: 'integer', cell: 'number', type: 'integer'},
  {key: 'data', display_name: 'data', display_type: 'jsonb', cell: 'Json', type: 'jsonb'},
  {key: 'note', display_name: 'note', display_type: 'text', cell: 'string', type: 'text'},
];

const rows = [
  {id: 1, data: '{"a":1}', note: null, __pk: 'r1'},
  {id: 2, data: null, note: 'second', __pk: 'r2'},
];

describe('RecordView', ()=>{
  const RecordViewWithTheme = withTheme(RecordView);

  const renderView = (props={})=>render(
    <RecordViewWithTheme
      rows={rows}
      columns={columns}
      rowIdx={0}
      onRowIdxChange={jest.fn()}
      startRowNum={1}
      dataChangeStore={{}}
      rowKeyGetter={(r)=>r.__pk}
      columnComments={{id: 'Primary key'}}
      showComments={true}
      onShowCommentsChange={jest.fn()}
      {...props}
    />
  );

  const bodyRows = (container)=>container.querySelectorAll('tbody tr');

  it('shows one line per column with its value and comment', ()=>{
    const {container} = renderView();
    expect(screen.getByText('Row 1 (1 of 2 on this page)')).toBeInTheDocument();
    expect(bodyRows(container).length).toBe(3);
    expect(screen.getByText('Comment')).toBeInTheDocument();
    expect(screen.getByText('Primary key')).toBeInTheDocument();
    expect(screen.getByText('[null]')).toBeInTheDocument();
    expect(screen.getByText(/"a": 1/)).toBeInTheDocument();
  });

  it('shows the row number relative to the page start', ()=>{
    renderView({rowIdx: 1, startRowNum: 1001});
    expect(screen.getByText('Row 1002 (2 of 2 on this page)')).toBeInTheDocument();
    expect(screen.getByText('second')).toBeInTheDocument();
  });

  it('hides the comment column when comments are off', ()=>{
    renderView({showComments: false});
    expect(screen.queryByText('Comment')).not.toBeInTheDocument();
    expect(screen.queryByText('Primary key')).not.toBeInTheDocument();
  });

  it('shows the loading state until the comments are fetched', ()=>{
    renderView({columnComments: null});
    expect(screen.getByText('Comment (loading...)')).toBeInTheDocument();
  });

  it('tells when the comments could not be loaded', ()=>{
    renderView({columnComments: null, columnCommentsFailed: true});
    expect(screen.getByText('Comment (could not be loaded)')).toBeInTheDocument();
  });

  it('shows columns named like object properties', ()=>{
    const names = ['__proto__', 'constructor'];
    const {container} = renderView({
      columns: names.map((n)=>({key: n, display_name: n, display_type: 'text', cell: 'string', type: 'text'})),
      columnComments: {},
    });
    expect(bodyRows(container).length).toBe(2);
    expect(container.querySelector('.RecordView-comment').textContent).toBe('');
    expect(container.querySelector('.RecordView-editedValue')).toBeNull();
  });

  it('reports the comments checkbox change', ()=>{
    const onShowCommentsChange = jest.fn();
    renderView({onShowCommentsChange});
    fireEvent.click(screen.getByRole('checkbox'));
    expect(onShowCommentsChange).toHaveBeenCalledWith(false);
  });

  it('navigates with the arrow keys within the page', ()=>{
    const onRowIdxChange = jest.fn();
    const {container} = renderView({onRowIdxChange});
    const view = container.querySelector('[data-test="record-view"]');

    fireEvent.keyDown(view, {key: 'ArrowLeft'});
    expect(onRowIdxChange).not.toHaveBeenCalled();

    fireEvent.keyDown(view, {key: 'ArrowRight'});
    expect(onRowIdxChange).toHaveBeenCalledWith(1);
  });

  it('leaves browser shortcuts and the filter box alone', ()=>{
    const onRowIdxChange = jest.fn();
    const {container} = renderView({onRowIdxChange});
    const view = container.querySelector('[data-test="record-view"]');

    fireEvent.keyDown(view, {key: 'ArrowRight', altKey: true});
    fireEvent.keyDown(view, {key: 'ArrowRight', metaKey: true});
    fireEvent.keyDown(screen.getByPlaceholderText('Filter columns'), {key: 'ArrowRight'});
    expect(onRowIdxChange).not.toHaveBeenCalled();

    // The checkbox keeps the focus once clicked.
    fireEvent.keyDown(screen.getByRole('checkbox'), {key: 'ArrowRight'});
    expect(onRowIdxChange).toHaveBeenCalledWith(1);
  });

  it('keeps the focus when the clicked button gets disabled', async ()=>{
    const {container} = renderView();
    const next = container.querySelector('button[data-label="Next row (Right arrow)"]');
    await act(async ()=>next.focus());
    await act(async ()=>{fireEvent.click(next);});
    expect(container.querySelector('[data-test="record-view"]')).toHaveFocus();
  });

  it('uses the results grid font size', ()=>{
    const {container} = renderView({fontScale: 2});
    expect(container.querySelector('.RecordView-body')).toHaveStyle({fontSize: '24px'});
  });

  it('filters the columns by name', ()=>{
    const {container} = renderView();
    fireEvent.change(screen.getByPlaceholderText('Filter columns'), {target: {value: 'NO'}});
    expect(bodyRows(container).length).toBe(1);
    expect(screen.getByText('note')).toBeInTheDocument();
  });

  it('marks a row that is to be deleted', ()=>{
    renderView({dataChangeStore: {deleted: {r1: {}}}});
    expect(screen.getByText('Marked for deletion')).toBeInTheDocument();
  });

  it('shows a message when there is no row', ()=>{
    renderView({rows: []});
    expect(screen.getByText('No rows to display.')).toBeInTheDocument();
  });
});

describe('formatRecordValue', ()=>{
  it('formats null and default values', ()=>{
    expect(formatRecordValue(null, {})).toEqual({text: '[null]', muted: true});
    expect(formatRecordValue(undefined, {has_default_val: true})).toEqual({text: '[default]', muted: true});
  });

  it('shows binary data as a placeholder or as hex', ()=>{
    expect(formatRecordValue('binary data', {cell: 'binary'})).toEqual({text: '[binary data]', muted: true});
    expect(formatRecordValue('\\x01ff', {cell: 'binary'})).toEqual({text: '\\x01ff', muted: false});
  });

  it('pretty prints JSON but not JSON arrays or invalid JSON', ()=>{
    expect(formatRecordValue('{"a":1}', {cell: 'Json', type: 'jsonb'}).text).toBe('{\n  "a": 1\n}');
    expect(formatRecordValue('{"{\\"a\\":1}"}', {cell: 'string', type: 'jsonb[]'}).text).toBe('{"{\\"a\\":1}"}');
    expect(formatRecordValue('{bad', {cell: 'Json', type: 'json'}).text).toBe('{bad');
  });

  it('keeps JSON numbers exactly as they are', ()=>{
    expect(formatRecordValue('{"a":12345678901234567890,"b":10.00}', {cell: 'Json'}).text)
      .toBe('{\n  "a": 12345678901234567890,\n  "b": 10.00\n}');
  });

  it('cuts huge values and tells their length', ()=>{
    const res = formatRecordValue('x'.repeat(MAX_VALUE_LENGTH + 1), {cell: 'string'});
    expect(res.text.length).toBe(MAX_VALUE_LENGTH + 1);
    expect(res.text.endsWith('\u2026')).toBe(true);
    expect(res.fullLength).toBe(MAX_VALUE_LENGTH + 1);
  });

  it('shows the full value of long text', ()=>{
    const long = 'x'.repeat(10000);
    expect(formatRecordValue(long, {cell: 'string'}).text).toBe(long);
  });
});
