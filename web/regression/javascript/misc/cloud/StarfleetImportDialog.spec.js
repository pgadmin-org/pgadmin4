/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axios from 'axios';
import MockAdapter from 'axios-mock-adapter';
import pgAdmin from 'sources/pgadmin';
import { genericBeforeEach, withBrowser } from '../../genericFunctions';
import { StarfleetImportContent } from '../../../../pgadmin/misc/cloud/static/js/StarfleetImportDialog';

const BASE = '/misc/cloud/starfleet/';
const AUTH_OPTIONS = BASE + 'signin_options/';
const INVENTORY = BASE + 'inventory/';
const IMPORT = BASE + 'import/';
const VERIFY = BASE + 'verify_credentials/';
const GROUP = {id: 'group-item'};
const ok = (data)=>[200, {success: 1, data}];

const ITEMS = [
  {db_id: 'd1', branch_id: null, label: 'alpha', status: 'available', host: 'a.example.com', port: 5432, reachable: true, can_allowlist: true},
  {db_id: 'd1', branch_id: 'b1', label: 'alpha/dev', status: 'available', host: 'b.example.com', port: 5432, reachable: false, can_allowlist: false},
  {db_id: 'd2', branch_id: null, label: 'beta', status: 'available', host: 'c.example.com', port: 5432, reachable: false, can_allowlist: true},
];

describe('StarfleetImportContent', ()=>{
  let networkMock;
  let onClose;
  const Content = withBrowser(StarfleetImportContent);
  const importBodies = ()=>networkMock.history.post
    .filter((r)=>r.url == IMPORT).map((r)=>JSON.parse(r.data));

  let view;
  const renderDialog = async ()=>{
    await act(async ()=>{
      view = render(<Content gid={3} groupItem={GROUP} onClose={onClose} />);
    });
  };

  // pgEdge sign-in is off, so the credentials form is shown. The form
  // focuses its first input 200ms after mounting, which would redirect
  // keystrokes still being typed, so wait for that first.
  const typeCredentials = async ()=>{
    await screen.findAllByText('Auth ID');
    const boxes = document.querySelectorAll('input[type="text"], input[type="password"]');
    await waitFor(()=>expect(boxes[0]).toHaveFocus());
    await userEvent.type(boxes[0], 'client-1');
    await userEvent.type(boxes[1], 'secret-1');
    await userEvent.click(screen.getByRole('button', {name: 'Next'}));
  };

  const signInWithCredentials = async ()=>{
    await typeCredentials();
    await screen.findByText(/^alpha \(/);
  };

  beforeEach(()=>{
    genericBeforeEach();
    networkMock = new MockAdapter(axios);
    onClose = jest.fn();
    pgAdmin.Browser.tree = {refresh: jest.fn(()=>Promise.resolve())};
    networkMock.onGet(AUTH_OPTIONS).reply(()=>ok({user_signin: false, allow_save_password: true}));
    networkMock.onPost(VERIFY).reply(()=>ok({tenant_name: 'Test Tenant'}));
    networkMock.onGet(INVENTORY).reply(()=>ok({client_ip: '198.51.100.7', items: ITEMS}));
    networkMock.onPost(BASE + 'clear_session/').reply(()=>ok({}));
  });

  afterEach(()=>{
    // Unmount while the mock is in place: closing signs out.
    cleanup();
    networkMock.restore();
  });

  it('shows the sign-in step first and signs in with credentials', async ()=>{
    await renderDialog();
    expect(await screen.findAllByText('Auth ID')).not.toHaveLength(0);
    expect(screen.queryByText(/alpha/)).not.toBeInTheDocument();
    await signInWithCredentials();
    const verify = networkMock.history.post.find((r)=>r.url == VERIFY);
    expect(JSON.parse(verify.data).secret).toEqual(expect.objectContaining({client_id: 'client-1', client_secret: 'secret-1'}));
  });

  it('lists each item with its reachability', async ()=>{
    await renderDialog();
    await signInWithCredentials();
    expect(screen.getByText(/^beta \(/)).toBeInTheDocument();
    expect(screen.getAllByText('not reachable')).toHaveLength(1);
    expect(screen.getByText('Not reachable from this address. Recreate the branch with this address allowed.')).toBeInTheDocument();
  });

  it('selects only reachable items that are available', async ()=>{
    networkMock.onGet(INVENTORY).reply(()=>ok({client_ip: '198.51.100.7', items: [
      ...ITEMS,
      {db_id: 'd3', branch_id: null, label: 'gamma', status: 'creating', host: 'd.example.com', port: 5432, reachable: true, can_allowlist: true},
    ]}));
    await renderDialog();
    await signInWithCredentials();
    expect(screen.getByLabelText(/^alpha \(/)).toBeChecked();
    expect(screen.getByLabelText(/^gamma \(/)).not.toBeChecked();
  });

  it('keeps Next disabled until the inventory has loaded', async ()=>{
    let release;
    networkMock.onGet(INVENTORY).reply(()=>new Promise((resolve)=>{
      release = ()=>resolve(ok({client_ip: '198.51.100.7', items: ITEMS}));
    }));
    await renderDialog();
    await typeCredentials();
    await waitFor(()=>expect(release).toBeDefined());
    await act(async ()=>{ await new Promise((r)=>setTimeout(r, 50)); });
    expect(screen.getByRole('button', {name: 'Next'})).toBeDisabled();
    await act(async ()=>release());
    await screen.findByText(/^alpha \(/);
  });

  it('refuses to import more than 200 items at once', async ()=>{
    const many = Array.from({length: 201}, (_v, n)=>({
      db_id: `d${n}`, branch_id: null, label: n ? `db${n}` : 'alpha', status: 'available',
      host: 'a.example.com', port: 5432, reachable: true, can_allowlist: true,
    }));
    networkMock.onGet(INVENTORY).reply(()=>ok({client_ip: '198.51.100.7', items: many}));
    await renderDialog();
    await signInWithCredentials();
    expect(screen.getByText('Select at most 200 databases or branches to import at once.')).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Import'})).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/^alpha \(/));
    expect(screen.getByRole('button', {name: 'Import'})).toBeEnabled();
  });

  it('disables Add my IP unless a selected item can be allowlisted', async ()=>{
    await renderDialog();
    await signInWithCredentials();
    const label = 'Add my IP address (198.51.100.7) to the selected databases\' allowlists';
    // Only the reachable database is selected, and it can be allowlisted.
    expect(screen.getByLabelText(label)).toBeEnabled();
    await userEvent.click(screen.getByLabelText(/^alpha \(/));
    expect(screen.getByLabelText(label)).toBeDisabled();
  });

  it('posts the selected items, role and options', async ()=>{
    networkMock.onPost(IMPORT).reply(()=>ok({results: [
      {db_id: 'd1', branch_id: null, label: 'alpha', sid: 5, outcome: 'added', messages: []},
    ]}));
    await renderDialog();
    await signInWithCredentials();
    await userEvent.click(screen.getByLabelText(/^beta \(/));
    await userEvent.click(screen.getByLabelText('Save password'));
    await userEvent.click(screen.getByLabelText(/^Add my IP address/));
    fireEvent.keyDown(screen.getByLabelText('Connect as'), {key: 'ArrowDown'});
    expect(await screen.findByText('Application (read only)')).toBeInTheDocument();
    expect(screen.getByText('Application')).toBeInTheDocument();
    fireEvent.click(screen.getByText('Application'));
    await userEvent.click(screen.getByRole('button', {name: 'Import'}));
    await screen.findByText(/Added/);
    expect(importBodies()).toEqual([{
      gid: 3, role: 'app',
      items: [{db_id: 'd1', branch_id: null}, {db_id: 'd2', branch_id: null}],
      save_password: true, add_my_ip: true,
    }]);
  });

  it('defaults the role to admin', async ()=>{
    networkMock.onPost(IMPORT).reply(()=>ok({results: []}));
    await renderDialog();
    await signInWithCredentials();
    await userEvent.click(screen.getByRole('button', {name: 'Import'}));
    await act(async ()=>{});
    expect(importBodies()[0].role).toBe('admin');
    expect(importBodies()[0].save_password).toBe(false);
  });

  it('disables Save password and sends false when the server forbids it', async ()=>{
    networkMock.onGet(AUTH_OPTIONS).reply(()=>ok({user_signin: false, allow_save_password: false}));
    networkMock.onPost(IMPORT).reply(()=>ok({results: []}));
    await renderDialog();
    await signInWithCredentials();
    expect(screen.getByLabelText('Save password')).toBeDisabled();
    await userEvent.click(screen.getByRole('button', {name: 'Import'}));
    await act(async ()=>{});
    expect(importBodies()[0].save_password).toBe(false);
  });

  it('shows each outcome and message, and refreshes the group', async ()=>{
    networkMock.onPost(IMPORT).reply(()=>ok({results: [
      {db_id: 'd1', branch_id: null, label: 'alpha', sid: 5, outcome: 'added', messages: []},
      {db_id: 'd2', branch_id: null, label: 'beta', sid: null, outcome: 'error', messages: ['Could not fetch the password.']},
    ]}));
    await renderDialog();
    await signInWithCredentials();
    await userEvent.click(screen.getByRole('button', {name: 'Import'}));
    expect(await screen.findByText('alpha: Added')).toBeInTheDocument();
    expect(screen.getByText('beta: Failed')).toBeInTheDocument();
    expect(screen.getByText('Could not fetch the password.')).toBeInTheDocument();
    expect(pgAdmin.Browser.tree.refresh).toHaveBeenCalledWith(GROUP);
    await userEvent.click(screen.getByRole('button', {name: 'Close'}));
    expect(onClose).toHaveBeenCalled();
  });

  it('refreshes the group and returns to sign-in after a 401 on import', async ()=>{
    networkMock.onPost(IMPORT).reply(401, {success: 0, errormsg: 'Sign in to pgEdge Starfleet again.'});
    await renderDialog();
    await signInWithCredentials();
    await userEvent.click(screen.getByRole('button', {name: 'Import'}));
    expect(await screen.findByText('Sign in to pgEdge Starfleet again.')).toBeInTheDocument();
    expect(pgAdmin.Browser.tree.refresh).toHaveBeenCalledWith(GROUP);
    expect((await screen.findAllByText('Auth ID')).length).toBeGreaterThan(0);
  });

  it('shows items saved before a 401 on import, then offers sign-in', async ()=>{
    networkMock.onPost(IMPORT).reply(401, {success: 0, errormsg: 'Sign in to pgEdge Starfleet again.', data: {results: [
      {db_id: 'd1', branch_id: null, label: 'alpha', sid: 5, outcome: 'added', messages: []},
    ]}});
    await renderDialog();
    await signInWithCredentials();
    await userEvent.click(screen.getByRole('button', {name: 'Import'}));
    expect(await screen.findByText('alpha: Added')).toBeInTheDocument();
    expect(screen.getByText('Sign in to pgEdge Starfleet again.')).toBeInTheDocument();
    expect(pgAdmin.Browser.tree.refresh).toHaveBeenCalledWith(GROUP);
    await userEvent.click(screen.getByRole('button', {name: 'Sign in again'}));
    expect((await screen.findAllByText('Auth ID')).length).toBeGreaterThan(0);
  });

  it('refreshes the group after any other failed import', async ()=>{
    networkMock.onPost(IMPORT).reply(500, {success: 0, errormsg: 'Boom.'});
    await renderDialog();
    await signInWithCredentials();
    await userEvent.click(screen.getByRole('button', {name: 'Import'}));
    expect(await screen.findByText('Boom.')).toBeInTheDocument();
    expect(pgAdmin.Browser.tree.refresh).toHaveBeenCalledWith(GROUP);
  });

  it('returns to sign-in after a 401 from inventory', async ()=>{
    networkMock.onGet(INVENTORY).reply(401, {success: 0, errormsg: 'Sign in to pgEdge Starfleet again.'});
    await renderDialog();
    await typeCredentials();
    expect(await screen.findByText('Sign in to pgEdge Starfleet again.')).toBeInTheDocument();
    expect((await screen.findAllByText('Auth ID')).length).toBeGreaterThan(0);
  });

  it('signs in with a pgEdge account and confirms the tenant', async ()=>{
    networkMock.onGet(AUTH_OPTIONS).reply(()=>ok({user_signin: true, allow_save_password: true}));
    networkMock.onPost(BASE + 'signin/start/').reply(()=>ok({
      user_code: 'ABCD-EFGH', verification_uri: 'https://auth.example.com/activate',
      verification_uri_complete: 'https://auth.example.com/activate?user_code=ABCD-EFGH',
      expires_in: 900, interval: 0.01,
    }));
    networkMock.onPost(BASE + 'signin/poll/').reply(()=>ok({
      status: 'complete', tenant_id: 't1', tenants: [{value: 't1', label: 't1'}],
    }));
    networkMock.onPost(BASE + 'select_tenant/').reply(()=>ok({}));
    await renderDialog();
    await userEvent.click(await screen.findByRole('button', {name: 'Sign in'}));
    await waitFor(()=>expect(screen.getByRole('button', {name: 'Next'})).toBeEnabled());
    await userEvent.click(screen.getByRole('button', {name: 'Next'}));
    await screen.findByText(/^alpha \(/);
    const select = networkMock.history.post.find((r)=>r.url == BASE + 'select_tenant/');
    expect(JSON.parse(select.data)).toEqual({tenant_id: 't1'});
    expect(networkMock.history.post.some((r)=>r.url == VERIFY)).toBe(false);
  });

  it('shows why a pgEdge account sign-in failed', async ()=>{
    networkMock.onGet(AUTH_OPTIONS).reply(()=>ok({user_signin: true, allow_save_password: true}));
    networkMock.onPost(BASE + 'signin/start/').reply(()=>ok({
      user_code: 'ABCD-EFGH', verification_uri: 'https://auth.example.com/activate',
      verification_uri_complete: 'https://auth.example.com/activate?user_code=ABCD-EFGH',
      expires_in: 900, interval: 0.01,
    }));
    networkMock.onPost(BASE + 'signin/poll/').reply(()=>ok({
      status: 'denied', message: 'The sign-in was refused: no.',
    }));
    await renderDialog();
    await userEvent.click(await screen.findByRole('button', {name: 'Sign in'}));
    expect(await screen.findByText('The sign-in was refused: no.')).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Next'})).toBeDisabled();
  });

  it('signs out of pgEdge Starfleet when closed', async ()=>{
    await renderDialog();
    expect(networkMock.history.post.some((r)=>r.url == BASE + 'clear_session/')).toBe(false);
    await act(async ()=>{ view.unmount(); });
    expect(networkMock.history.post.some((r)=>r.url == BASE + 'clear_session/')).toBe(true);
  });
});
