/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { useState } from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { withTheme } from '../fake_theme';
import PgTable from '../../../pgadmin/static/js/components/PgTable';
import { applyRowSelection } from '../../../pgadmin/tools/grant_wizard/static/js/select_rows';

const columns = [{header: 'Name', accessorKey: 'name', enableSorting: false}];

function Wizard({data, onChange}) {
  const [selected, setSelected] = useState({});
  onChange(selected);
  return (
    <PgTable
      caveTable={false}
      tableNoBorder={false}
      height={300}
      columns={columns}
      data={data}
      hasSelectRow={true}
      selectedRows={selected}
      setSelectedRows={(updater) => setSelected(
        (prev) => applyRowSelection(prev, updater, data)
      )}
    />
  );
}

const picked = (selection) => Object.keys(selection).filter((id) => selection[id]).sort();

describe('Grant Wizard applyRowSelection through the Select All Rows checkbox', () => {
  let ThemedWizard = withTheme(Wizard);

  const clickHeader = () => fireEvent.click(screen.getByLabelText('Select All Rows'));

  const run = (data, clicks) => {
    let current = {};
    render(<ThemedWizard data={data} onChange={(sel) => { current = sel; }} />);
    const history = [];
    clicks.forEach((click) => {
      click();
      history.push(picked(current));
    });
    return history;
  };

  it('selects everything but the one schema, then clears on the next click', () => {
    const data = [
      {object_type: 'Schema', name: 'app'},
      {object_type: 'Table', name: 't1'},
      {object_type: 'Table', name: 't2'},
    ];
    expect(run(data, [clickHeader, clickHeader, clickHeader]))
      .toEqual([['1', '2'], [], ['1', '2']]);
  });

  it('does the same with several schemas', () => {
    const data = [
      {object_type: 'Schema', name: 'app'},
      {object_type: 'Table', name: 't1'},
      {object_type: 'Table', name: 't2'},
      {object_type: 'Schema', name: 'public'},
    ];
    expect(run(data, [clickHeader, clickHeader, clickHeader]))
      .toEqual([['1', '2'], [], ['1', '2']]);
  });

  it('still lets a schema be ticked by hand once the rest is selected', () => {
    const data = [
      {object_type: 'Schema', name: 'app'},
      {object_type: 'Table', name: 't1'},
      {object_type: 'Table', name: 't2'},
    ];
    const tickSchema = () => fireEvent.click(screen.getAllByLabelText('Select Row')[0]);
    expect(run(data, [clickHeader, tickSchema]))
      .toEqual([['1', '2'], ['0', '1', '2']]);
  });

  it('keeps rows selected outside the search when Select All Rows is used', () => {
    const data = [
      {object_type: 'Table', name: 'alpha'},
      {object_type: 'Table', name: 'beta1'},
      {object_type: 'Table', name: 'beta2'},
      {object_type: 'Schema', name: 'betaschema'},
    ];
    const tickAlpha = () => fireEvent.click(screen.getAllByLabelText('Select Row')[0]);
    const search = () => fireEvent.change(
      screen.getByPlaceholderText('Search'), {target: {value: 'beta'}}
    );
    // Search by itself selects nothing; the rows ticked before it must survive
    // both the select-all and the clear that follow.
    expect(run(data, [tickAlpha, search, clickHeader, clickHeader]))
      .toEqual([['0'], ['0'], ['0', '1', '2'], ['0']]);
  });

  it('selects the schemas when there is nothing else', () => {
    const data = [
      {object_type: 'Schema', name: 'app'},
      {object_type: 'Schema', name: 'public'},
    ];
    expect(run(data, [clickHeader, clickHeader]))
      .toEqual([['0', '1'], []]);
  });
});

describe('Grant Wizard applyRowSelection', () => {
  const rows = [
    {object_type: 'Schema', name: 'app'},
    {object_type: 'Table', name: 't1'},
    {object_type: 'Schema', name: 'public'},
  ];
  const selectAll = () => ({0: true, 1: true, 2: true});

  it('keeps a schema that was ticked before Select All Rows', () => {
    expect(applyRowSelection({0: true}, selectAll, rows)).toEqual({0: true, 1: true});
  });

  it('passes a plain selection through', () => {
    expect(applyRowSelection({}, {1: true}, rows)).toEqual({1: true});
  });
});
