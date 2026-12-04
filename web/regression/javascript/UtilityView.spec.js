/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axios from 'axios';
import MockAdapter from 'axios-mock-adapter';
import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import { genericBeforeEach, withBrowser } from './genericFunctions';
import { UtilityViewContent } from '../../pgadmin/static/js/UtilityView';

const URL = '/utility/save/';
const JSON_TYPE = {'content-type': 'application/json'};
const conflict = (data={})=>[409, {errormsg: 'Needs confirmation', data}, JSON_TYPE];

class NameSchema extends BaseUISchema {
  constructor() {
    super({name: ''});
  }

  get baseFields() {
    return [{id: 'name', label: 'Name', type: 'text', group: null}];
  }
}

describe('UtilityViewContent save', ()=>{
  const Content = withBrowser(UtilityViewContent);
  let networkMock, onSave, onClose, onSaveError;

  const bodies = ()=>networkMock.history.post.map((r)=>JSON.parse(r.data));

  const saveWith = async (props={})=>{
    await act(async ()=>{
      render(
        <Content
          schema={new NameSchema()}
          actionType='create'
          formType='dialog'
          urlBase={URL}
          extraData={{target: 'x'}}
          saveBtnName='Go'
          onSave={onSave}
          onClose={onClose}
          {...props}
        />
      );
    });
    const user = userEvent.setup();
    await user.type(screen.getByRole('textbox'), 'abc');
    const save = screen.getByRole('button', {name: 'Go'});
    await waitFor(()=>expect(save).toBeEnabled());
    await user.click(save);
  };

  beforeEach(()=>{
    genericBeforeEach();
    networkMock = new MockAdapter(axios);
    onSave = jest.fn();
    onClose = jest.fn();
    onSaveError = jest.fn();
  });

  afterEach(()=>{
    cleanup();
    networkMock.restore();
  });

  it('shows the error and stays open when there is no onSaveError', async ()=>{
    networkMock.onPost(URL).reply(...conflict({reason: 'needs_confirmation'}));
    await saveWith();

    await screen.findByText('Needs confirmation');
    expect(bodies()).toHaveLength(1);
    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it('resends with the handler result and completes like a success', async ()=>{
    networkMock.onPost(URL)
      .replyOnce(...conflict({reason: 'needs_confirmation', oid: 5}))
      .onPost(URL).replyOnce(200, {success: 1, data: {job_id: 7}});
    onSaveError.mockResolvedValue({confirmed_oid: 5});
    await saveWith({onSaveError});

    await waitFor(()=>expect(onClose).toHaveBeenCalledTimes(1));
    expect(onSaveError).toHaveBeenCalledTimes(1);
    expect(onSaveError.mock.calls[0][0].response.status).toBe(409);
    expect(onSaveError.mock.calls[0][1]).toEqual({name: 'abc'});
    expect(bodies()).toEqual([
      {name: 'abc', target: 'x'},
      {name: 'abc', target: 'x', confirmed_oid: 5},
    ]);
    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0][0]).toEqual({success: 1, data: {job_id: 7}});
  });

  it('rejects with the original error and keeps the form when the handler resolves undefined', async ()=>{
    networkMock.onPost(URL).reply(...conflict({reason: 'needs_confirmation'}));
    onSaveError.mockResolvedValue(undefined);
    await saveWith({onSaveError});

    await screen.findByText('Needs confirmation');
    expect(bodies()).toHaveLength(1);
    expect(onSave).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole('textbox')).toHaveValue('abc');
  });

  it('retries only once when the second request fails too', async ()=>{
    networkMock.onPost(URL).reply(...conflict());
    onSaveError.mockResolvedValue({confirmed_oid: 5});
    await saveWith({onSaveError});

    await screen.findByText('Needs confirmation');
    expect(bodies()).toHaveLength(2);
    expect(onSaveError).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
  });
});
