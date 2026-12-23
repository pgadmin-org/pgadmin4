/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import UserMappingSchema from '../../../pgadmin/browser/server_groups/servers/databases/foreign_data_wrappers/foreign_servers/user_mappings/static/js/user_mapping.ui';
import {genericBeforeEach, getCreateView, getEditView, getPropertiesView} from '../genericFunctions';
import { screen, waitFor, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

class MockSchema extends BaseUISchema {
  get baseFields() {
    return [];
  }
}

describe('UserMappingSchema', () => {

  let schemaObj;
  let getInitData = ()=>Promise.resolve({});

  beforeEach(() => {
    schemaObj = new UserMappingSchema(
      ()=>new MockSchema(),
      {
        role: ()=>[],
      },
      {
        name: 'postgres'
      }
    );
    genericBeforeEach();
  });

  it('create', async () => {
    await getCreateView(schemaObj);
  });

  it('edit', async () => {
    await getEditView(schemaObj, getInitData);
  });

  it('properties', async () => {
    await getPropertiesView(schemaObj, getInitData);
  });

  it('hides the value of a secret option and follows a rename', async () => {
    await getEditView(schemaObj, ()=>Promise.resolve({
      oid: 1, name: 'postgres', umoptions: [
        {umoption: 'host', umvalue: 'abc123'},
        {umoption: 'password', umvalue: 'hunter2'},
      ],
    }));
    const user = userEvent.setup();
    await user.click(screen.getByRole('tab', {name: 'Options'}));

    const typeOf = (value)=>screen.getByDisplayValue(value).getAttribute('type');
    const check = async (label, value, expected)=>{
      try { await waitFor(()=>expect(typeOf(value)).toBe(expected), {timeout: 5000}); }
      catch(e) {
        let got; try { got = typeOf(value); } catch(x) { got = 'missing'; }
        throw new Error(
          'STEP ' + label + ': expected ' + expected + ' got ' + got, {cause: e}
        );
      }
    };
    await check('initial host', 'abc123', 'text');
    await check('initial password', 'hunter2', 'password');
    expect(screen.queryAllByTitle('hunter2')).toHaveLength(0);

    // Renaming the option in the same row changes how its value is shown.
    const nameInput = screen.getByDisplayValue('host');
    fireEvent.change(nameInput, {target: {value: 'api_key'}});
    await check('after rename api_key', 'abc123', 'password');
    // The tooltip of the cell must not show the value either.
    await waitFor(()=>expect(screen.queryAllByTitle('abc123')).toHaveLength(0));

    fireEvent.change(nameInput, {target: {value: 'hostname'}});
    await check('after rename hostname', 'abc123', 'text');
    await waitFor(()=>expect(screen.queryAllByTitle('abc123')).toHaveLength(1));
  });
});
