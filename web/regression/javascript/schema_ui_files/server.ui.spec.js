/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import _ from 'lodash';
import axios from 'axios';
import MockAdapter from 'axios-mock-adapter';
import { screen, waitFor } from '@testing-library/react';
import pgAdmin from 'sources/pgadmin';
import current_user from 'pgadmin.user_management.current_user';
import ServerSchema, { getConnectionParameters, passexecForServerCopy, sharingForServerCopy, starfleetConnectionParams } from '../../../pgadmin/browser/server_groups/servers/static/js/server.ui';
import {genericBeforeEach, getCreateView, getEditView, getPropertiesView} from '../genericFunctions';

describe('ServerSchema', ()=>{

  const createSchemaObject = () => new ServerSchema([{
    label: 'Servers', value: 1,
  }], 0, {
    user_id: 'jasmine',
  });
  let schemaObj = createSchemaObject();
  let getInitData = ()=>Promise.resolve({});

  beforeEach(()=>{
    genericBeforeEach();
    pgAdmin.Browser.utils.support_ssh_tunnel = true;
  });

  it('create', async ()=>{
    await getCreateView(createSchemaObject());
  });

  it('edit', async ()=>{
    await getEditView(createSchemaObject(), getInitData);
  });

  it('properties', async ()=>{
    await getPropertiesView(createSchemaObject(), getInitData);
  });

  it('validate', ()=>{
    let state = {};
    let setError = jest.fn();

    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('gid', 'Server group must be specified.');

    state.gid = 1;
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('host', 'Either Host name or Service must be specified.');

    state.host = '127.0.0.1';
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('username', 'Username must be specified.');

    state.username = 'postgres';
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('port', 'Port must be specified.');

    state.port = 5432;
    state.use_ssh_tunnel = true;
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('tunnel_host', 'SSH Tunnel host must be specified.');

    state.service = 'pgservice';
    state.tunnel_host = 'localhost';
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('tunnel_port', 'SSH Tunnel port must be specified.');

    state.tunnel_port = 8080;
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('tunnel_username', 'SSH Tunnel username must be specified.');

    state.tunnel_username = 'jasmine';
    state.tunnel_authentication = true;
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('tunnel_identity_file', 'SSH Tunnel identity file must be specified.');

    state.tunnel_identity_file = '/file/path/xyz.pem';
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('tunnel_keep_alive', 'Keep alive must be specified. Specify 0 for no keep alive.');

    state.tunnel_keep_alive = 0;
    expect(schemaObj.validate(state, setError)).toBe(false);
  });

  describe('password exec command', ()=>{
    let origMode, origCommands, origUserId;
    const field = (schema, id) => _.find(schema.fields, (f)=>f.id==id);
    const setup = (serverMode, commands) => {
      pgAdmin.server_mode = serverMode;
      pgAdmin.server_passexec_commands = commands;
      return createSchemaObject();
    };

    beforeEach(()=>{
      origMode = pgAdmin.server_mode;
      origCommands = pgAdmin.server_passexec_commands;
      origUserId = current_user.id;
    });

    afterEach(()=>{
      pgAdmin.server_mode = origMode;
      pgAdmin.server_passexec_commands = origCommands;
      current_user.id = origUserId;
    });

    it('offers None and the configured names to an owner', ()=>{
      let schema = setup('True', ['vault']);
      let f = field(schema, 'passexec_name');
      expect(f.mode).toEqual(['properties', 'edit', 'create']);
      expect(f.visible({})).toBe(true);
      let type = f.type({id: 1, shared: false});
      expect(type.type).toBe('select');
      expect(type.options).toEqual([
        {label: 'None', value: '__none__'},
        {label: 'vault', value: 'vault'},
      ]);
      expect(field(schema, 'passexec_cmd').visible({})).toBe(false);
    });

    it('offers Inherit from owner to a non-owner of a shared server', ()=>{
      let schema = setup('True', ['vault']);
      current_user.id = 2;
      schema.userId = 1;
      let type = field(schema, 'passexec_name').type({id: 5, shared: true});
      expect(type.options).toEqual([
        {label: 'Inherit from owner', value: '__inherit__'},
        {label: 'None', value: '__none__'},
        {label: 'vault', value: 'vault'},
      ]);
    });

    it('does not offer Inherit to the owner of a shared server', ()=>{
      let schema = setup('True', ['vault']);
      current_user.id = 1;
      schema.userId = 1;
      let type = field(schema, 'passexec_name').type({id: 5, shared: true});
      expect(type.options.map((o)=>o.value)).toEqual(['__none__', 'vault']);
    });

    it('hides the select when no commands are configured', ()=>{
      let schema = setup('True', []);
      expect(field(schema, 'passexec_name').visible({})).toBe(false);
      expect(field(schema, 'passexec_cmd').visible({})).toBe(false);
      expect(field(schema, 'passexec_expiration').visible({})).toBe(false);
    });

    it('shows the expiration in server mode when commands are configured', ()=>{
      let schema = setup('True', ['vault']);
      expect(field(schema, 'passexec_expiration').visible({})).toBe(true);
    });

    it('shows the free text command only in desktop mode', ()=>{
      let schema = setup('False', []);
      expect(field(schema, 'passexec_cmd').visible({})).toBe(true);
      expect(field(schema, 'passexec_name').visible({})).toBe(false);
      expect(field(schema, 'passexec_expiration').visible({})).toBe(true);
    });

    it('disables the expiration according to the mode', ()=>{
      let schema = setup('True', ['vault']);
      let disabled = field(schema, 'passexec_expiration').disabled;
      expect(disabled({passexec_name: '__none__'})).toBe(true);
      expect(disabled({passexec_name: '__inherit__'})).toBe(true);
      expect(disabled({passexec_name: 'vault'})).toBe(false);

      schema = setup('False', []);
      disabled = field(schema, 'passexec_expiration').disabled;
      expect(disabled({passexec_cmd: ''})).toBe(true);
      expect(disabled({passexec_cmd: 'echo x'})).toBe(false);
    });

    it('defaults to None in server mode', ()=>{
      expect(setup('True', ['vault']).defaults.passexec_name).toBe('__none__');
      expect(setup('False', []).defaults.passexec_name).toBeUndefined();
    });

    it('turns an inherited command into none when copying a shared server', ()=>{
      let d = {name: 'x', passexec_name: '__inherit__', passexec_cmd: 'echo x'};
      expect(passexecForServerCopy(d)).toBe(d);
      expect(d.passexec_name).toBe('__none__');
      expect(d).not.toHaveProperty('passexec_cmd');
    });

    it('keeps a named or none command when copying a shared server', ()=>{
      expect(passexecForServerCopy({passexec_name: 'vault'}).passexec_name)
        .toBe('vault');
      expect(passexecForServerCopy({passexec_name: '__none__'}).passexec_name)
        .toBe('__none__');
    });
  });

  describe('pgEdge Starfleet hosts', ()=>{
    const defaults = [
      {'name': 'sslmode', 'value': 'prefer', 'keyword': 'sslmode'},
      {'name': 'connect_timeout', 'value': 10, 'keyword': 'connect_timeout'}];
    const hostField = (schema)=>_.find(schema.fields, (f)=>f.id=='host');

    it('requires SSL in place of the default prefer', ()=>{
      expect(starfleetConnectionParams('db-1.use2.pgedge.cloud', defaults))
        .toEqual([
          {'name': 'sslmode', 'value': 'require', 'keyword': 'sslmode'},
          defaults[1]]);
    });

    it('adds sslmode when it has been removed', ()=>{
      expect(starfleetConnectionParams('DB-1.USE2.PGEDGE.CLOUD.', [defaults[1]]))
        .toEqual([
          {'name': 'sslmode', 'value': 'require', 'keyword': 'sslmode'},
          defaults[1]]);
    });

    it('keeps an sslmode the user chose', ()=>{
      expect(starfleetConnectionParams('db-1.use2.pgedge.cloud', [
        {'name': 'sslmode', 'value': 'verify-full', 'keyword': 'sslmode'},
      ])).toBeUndefined();
    });

    it('leaves other hosts alone', ()=>{
      expect(starfleetConnectionParams('db.example.com', defaults)).toBeUndefined();
      expect(starfleetConnectionParams('pgedge.cloud.example.com', defaults)).toBeUndefined();
      expect(starfleetConnectionParams('', defaults)).toBeUndefined();
    });

    it('applies only to a new server', ()=>{
      let schema = createSchemaObject();
      let f = hostField(schema);
      expect(f.depChange({host: 'db-1.use2.pgedge.cloud', connection_params: defaults}))
        .toEqual({connection_params: [
          {'name': 'sslmode', 'value': 'require', 'keyword': 'sslmode'},
          defaults[1]]});
      expect(f.depChange({id: 1, host: 'db-1.use2.pgedge.cloud', connection_params: defaults}))
        .toBeUndefined();
    });
  });

  describe('server authentication method', ()=>{
    const field = (schema, id) => _.find(schema.fields, (f)=>f.id==id);
    const paramNames = (schema) => schema.paramSchema.vnameOptions().map((p)=>p.value);
    let origUserId;

    beforeEach(()=>{
      origUserId = current_user.id;
    });

    afterEach(()=>{
      current_user.id = origUserId;
    });

    it('defaults to password', ()=>{
      expect(createSchemaObject().defaults.auth_method).toBe('password');
    });

    it('offers password and the two OAuth methods, and no Entra', ()=>{
      let f = field(createSchemaObject(), 'auth_method');
      expect(f.type).toBe('select');
      expect(f.mode).toEqual(['properties', 'edit', 'create']);
      expect(f.options.map((o)=>o.value)).toEqual(
        ['password', 'oauth_direct', 'oauth_exchange']
      );
    });

    describe('Microsoft Entra ID', ()=>{
      let origAvailable;

      beforeEach(()=>{
        origAvailable = pgAdmin.entra_obo_available;
      });

      afterEach(()=>{
        pgAdmin.entra_obo_available = origAvailable;
      });

      it('is offered when the backend reports it available', ()=>{
        pgAdmin.entra_obo_available = true;
        let f = field(createSchemaObject(), 'auth_method');
        expect(f.options.map((o)=>o.value)).toEqual(
          ['password', 'oauth_direct', 'oauth_exchange', 'entra']
        );
        expect(f.options).toContainEqual({label: 'Microsoft Entra ID', value: 'entra'});
      });

      it('is not offered when the backend does not report it', ()=>{
        [false, undefined].forEach((available)=>{
          pgAdmin.entra_obo_available = available;
          expect(field(createSchemaObject(), 'auth_method').options.map((o)=>o.value))
            .not.toContain('entra');
        });
      });

      it('takes no database password and no OAuth parameters', ()=>{
        pgAdmin.entra_obo_available = true;
        let schema = createSchemaObject();
        expect(field(schema, 'password').disabled({auth_method: 'entra'})).toBe(true);
        expect(field(schema, 'save_password').disabled({auth_method: 'entra'})).toBe(true);
        field(schema, 'auth_method').depChange({auth_method: 'entra'});
        ['oauth_issuer', 'oauth_client_id', 'oauth_client_secret', 'oauth_scope']
          .forEach((name)=>expect(paramNames(schema)).not.toContain(name));
      });

      it('turns Kerberos off and disables it', ()=>{
        pgAdmin.entra_obo_available = true;
        let schema = createSchemaObject();
        expect(field(schema, 'kerberos_conn').disabled({auth_method: 'entra'})).toBe(true);
        expect(field(schema, 'auth_method').depChange({auth_method: 'entra', kerberos_conn: true}))
          .toEqual({kerberos_conn: false});
      });

      it('requires sslmode verify-full', ()=>{
        let schema = createSchemaObject();
        let setError = jest.fn();
        let state = {
          gid: 1, host: 'pg.example.test', username: 'user@example.test', port: 5432,
          auth_method: 'entra',
        };

        state.connection_params = [{name: 'sslmode', value: 'require', keyword: 'sslmode'}];
        expect(schema.validate(state, setError)).toBe(true);
        expect(setError).toHaveBeenCalledWith('auth_method', expect.stringContaining('verify-full'));

        state.connection_params = [];
        expect(schema.validate(state, setError)).toBe(true);

        state.connection_params = [{name: 'sslmode', value: 'verify-full', keyword: 'sslmode'}];
        setError.mockClear();
        expect(schema.validate(state, setError)).toBe(false);
        expect(setError).toHaveBeenCalledWith('auth_method', null);

        // So does every token method.
        ['oauth_direct', 'oauth_exchange'].forEach((method)=>{
          state.auth_method = method;
          state.connection_params = [{name: 'sslmode', value: 'require', keyword: 'sslmode'}];
          setError.mockClear();
          expect(schema.validate(state, setError)).toBe(true);
          expect(setError).toHaveBeenCalledWith('auth_method', expect.stringContaining('verify-full'));
        });

        // Password is left alone.
        state.auth_method = 'password';
        state.connection_params = [];
        expect(schema.validate(state, setError)).toBe(false);
      });
    });

    it('offers the OAuth parameters only for an OAuth method', ()=>{
      let schema = createSchemaObject();
      let oauth = ['oauth_issuer', 'oauth_client_id', 'oauth_client_secret', 'oauth_scope'];
      let depChange = field(schema, 'auth_method').depChange;

      expect(paramNames(schema)).toContain('sslmode');
      oauth.forEach((name)=>expect(paramNames(schema)).not.toContain(name));

      depChange({auth_method: 'oauth_direct'});
      oauth.forEach((name)=>expect(paramNames(schema)).toContain(name));
      expect(paramNames(schema)).toContain('sslmode');

      depChange({auth_method: 'oauth_exchange'});
      oauth.forEach((name)=>expect(paramNames(schema)).toContain(name));

      depChange({auth_method: 'password'});
      oauth.forEach((name)=>expect(paramNames(schema)).not.toContain(name));
    });

    describe('saved OAuth parameter rows', ()=>{
      const row = (name, value)=>({name, value, keyword: name});
      const saved = ()=>[
        row('sslmode', 'verify-full'), row('oauth_issuer', 'https://idp'),
        row('oauth_client_id', 'pg'), row('oauth_scope', 'openid'),
      ];
      const names = (params)=>params.map((p)=>p.name);

      it('are dropped when a method that does not use them is selected', ()=>{
        let depChange = field(createSchemaObject(), 'auth_method').depChange;
        ['password', 'entra'].forEach((method)=>{
          let change = depChange({auth_method: method, connection_params: saved()});
          expect(names(change.connection_params)).toEqual(['sslmode']);
        });
        expect(depChange({auth_method: 'oauth_direct', connection_params: saved()}))
          .toBeUndefined();
      });

      it('do not show when a server that does not use them is loaded', ()=>{
        let schema = createSchemaObject();
        ['password', 'entra'].forEach((method)=>{
          let state = {auth_method: method, connection_params: saved()};
          schema.initialise(state);
          expect(names(state.connection_params)).toEqual(['sslmode']);
        });
        let state = {auth_method: 'oauth_exchange', connection_params: saved()};
        schema.initialise(state);
        expect(state.connection_params.length).toBe(4);
      });
    });

    it('no longer has a token mode connection parameter', ()=>{
      expect(getConnectionParameters().map((p)=>p.value))
        .not.toContain('oauth_pgadmin_token_mode');
    });

    it('disables Kerberos while a token method is selected', ()=>{
      let schema = createSchemaObject();
      let kerberos = field(schema, 'kerberos_conn');
      expect(kerberos.deps).toContain('auth_method');
      expect(kerberos.disabled({auth_method: 'password'})).toBe(false);
      expect(kerberos.disabled({})).toBe(false);
      expect(kerberos.disabled({auth_method: 'oauth_direct'})).toBe(true);
      expect(kerberos.disabled({auth_method: 'oauth_exchange'})).toBe(true);
    });

    it('turns Kerberos off when a token method is selected', ()=>{
      let depChange = field(createSchemaObject(), 'auth_method').depChange;
      expect(depChange({auth_method: 'oauth_direct', kerberos_conn: true}))
        .toEqual({kerberos_conn: false});
      expect(depChange({auth_method: 'password', kerberos_conn: true}))
        .toBeUndefined();
    });

    it('lets a non-owner choose their own method', ()=>{
      let schema = createSchemaObject();
      current_user.id = 2;
      schema.userId = 1;
      let f = field(schema, 'auth_method');
      expect(f.readonly({id: 5, shared: true})).toBe(false);
      expect(field(schema, 'kerberos_conn').disabled({id: 5, shared: true, auth_method: 'password'})).toBe(true);
    });

    it('sends the endpoint shown with a non-owner\'s token opt-in', ()=>{
      let schema = createSchemaObject();
      current_user.id = 2;
      schema.userId = 1;
      let depChange = field(schema, 'auth_method').depChange;
      let state = {id: 5, shared: true, endpoint_hash: 'abc'};
      expect(depChange({...state, auth_method: 'oauth_direct'}))
        .toEqual({checked_endpoint: 'abc'});
      expect(depChange({...state, auth_method: 'password'}))
        .toEqual({checked_endpoint: undefined});
      // The owner sends none.
      schema.userId = 2;
      expect(depChange({...state, auth_method: 'oauth_direct'}))
        .toBeUndefined();
    });

    it('takes no database password for a token method', ()=>{
      let schema = createSchemaObject();
      expect(field(schema, 'password').disabled({auth_method: 'oauth_direct'})).toBe(true);
      expect(field(schema, 'password').disabled({auth_method: 'password'})).toBeFalsy();
      expect(field(schema, 'save_password').disabled({auth_method: 'oauth_exchange'})).toBe(true);
    });
  });

  describe('sharingForServerCopy', ()=>{
    it('clears the sharing of a copy made by a non-admin', ()=>{
      let d = {name: 'x', shared: true, shared_username: 'someone'};
      expect(sharingForServerCopy(d, {is_admin: false})).toBe(d);
      expect(d.shared).toBe(false);
      expect(d.shared_username).toBeNull();

      d = {shared: true, shared_username: 'someone'};
      sharingForServerCopy(d, undefined);
      expect(d.shared).toBe(false);
      expect(d.shared_username).toBeNull();
    });

    it('keeps the sharing of a copy made by an admin', ()=>{
      let d = {name: 'x', shared: true, shared_username: 'someone'};
      expect(sharingForServerCopy(d, {is_admin: true})).toBe(d);
      expect(d.shared).toBe(true);
      expect(d.shared_username).toBe('someone');
    });

    it('leaves a server that is not shared untouched', ()=>{
      let d = {name: 'x', shared: false, shared_username: 'someone'};
      sharingForServerCopy(d, {is_admin: false});
      expect(d).toEqual({name: 'x', shared: false, shared_username: 'someone'});
    });
  });

  describe('Test Connection', ()=>{
    const url = '/browser/server/test_connection/1/';
    let networkMock, origNotifier;

    const createSchema = ()=>new ServerSchema([{label: 'Servers', value: 1}], 0, {
      gid: 1, name: 'test', host: 'localhost', username: 'postgres',
    });

    beforeEach(()=>{
      networkMock = new MockAdapter(axios);
      origNotifier = pgAdmin.Browser.notifier;
      pgAdmin.Browser.notifier = {
        success: jest.fn(), error: jest.fn(), pgNotifier: jest.fn(),
      };
    });

    afterEach(()=>{
      networkMock.restore();
      pgAdmin.Browser.notifier = origNotifier;
    });

    it('is only offered when creating a server', ()=>{
      const schema = createSchema();
      expect(schema.getFooterButtons('create').map((b)=>b.id)).toEqual(['test-connection']);
      expect(schema.getFooterButtons('edit')).toEqual([]);
      expect(schema.getFooterButtons('properties')).toEqual([]);
    });

    it('posts the dialog data and shows the result', async ()=>{
      networkMock.onPost(url).reply(200, {success: 1, info: 'Connection successful.'});
      const {user} = await getCreateView(createSchema());

      await user.click(screen.getByRole('button', {name: 'Test Connection'}));

      await waitFor(()=>{
        expect(pgAdmin.Browser.notifier.success).toHaveBeenCalledWith('Connection successful.');
      });
      expect(networkMock.history.post.length).toBe(1);
      const sent = JSON.parse(networkMock.history.post[0].data);
      expect(sent.host).toBe('localhost');
      expect(sent.username).toBe('postgres');
      expect(sent.gid).toBe(1);
    });

    it('does not test a connection whilst the dialog has an error', async ()=>{
      const schema = new ServerSchema([{label: 'Servers', value: 1}], 0, {gid: 1});
      const {user} = await getCreateView(schema);

      await user.click(screen.getByRole('button', {name: 'Test Connection'}));

      expect(pgAdmin.Browser.notifier.error).toHaveBeenCalled();
      expect(networkMock.history.post.length).toBe(0);
    });

    it('reports a failed connection', async ()=>{
      networkMock.onPost(url).reply(401, {success: 0, errormsg: 'Unable to connect to server'});
      const {user} = await getCreateView(createSchema());

      await user.click(screen.getByRole('button', {name: 'Test Connection'}));

      await waitFor(()=>{
        expect(pgAdmin.Browser.notifier.pgNotifier).toHaveBeenCalled();
      });
      expect(pgAdmin.Browser.notifier.pgNotifier.mock.calls[0][0]).toBe('error');
      expect(pgAdmin.Browser.notifier.success).not.toHaveBeenCalled();
    });

    describe('when the token method needs a new sign-in', ()=>{
      const signInAgain = {success: 0, result: {
        sid: null, sign_in_again: true, errmsg: 'Multi-factor authentication is required.',
      }};
      const schemaState = {
        errors: {}, setMessage: jest.fn(),
        changes: ()=>({gid: 1, name: 'test', host: 'db.example.com', auth_method: 'entra'}),
      };
      let openSpy;

      beforeEach(()=>{
        pgAdmin.Browser.notifier.confirm = jest.fn();
        openSpy = jest.spyOn(window, 'open');
      });

      afterEach(()=>{
        openSpy.mockRestore();
      });

      it('offers to sign in again instead of reporting a failure', async ()=>{
        networkMock.onPost(url).reply(428, signInAgain);

        await createSchema().testConnection(schemaState);

        expect(pgAdmin.Browser.notifier.confirm).toHaveBeenCalled();
        expect(pgAdmin.Browser.notifier.confirm.mock.calls[0][1]).toContain(
          'Multi-factor authentication is required.');
        expect(pgAdmin.Browser.notifier.pgNotifier).not.toHaveBeenCalled();
        // Nothing is opened until the user agrees.
        expect(openSpy).not.toHaveBeenCalled();
      });

      it('opens the sign-in pop-up when agreed, then tests again', async ()=>{
        networkMock.onPost(url).replyOnce(428, signInAgain)
          .onPost(url).replyOnce(200, {success: 1, info: 'Connection successful.'});
        openSpy.mockReturnValue({closed: false, close: jest.fn(),
          location: {pathname: '/oauth2/renewed'}});

        await createSchema().testConnection(schemaState);
        pgAdmin.Browser.notifier.confirm.mock.calls[0][2]();

        expect(openSpy).toHaveBeenCalledWith(
          expect.stringContaining('renew'), 'pgadmin_sign_in_again', expect.any(String));
        await waitFor(()=>{
          expect(pgAdmin.Browser.notifier.success).toHaveBeenCalledWith('Connection successful.');
        });
        expect(networkMock.history.post.length).toBe(2);
      });

      it('stops waiting for an earlier sign-in when another starts', async ()=>{
        networkMock.onPost(url).replyOnce(428, signInAgain)
          .onPost(url).replyOnce(428, signInAgain)
          .onPost(url).reply(200, {success: 1, info: 'Connection successful.'});
        // Both sign-ins use the one named pop-up, still at the identity
        // provider until the user finishes.
        const popup = {closed: false, close: jest.fn(),
          location: {pathname: '/authorize'}};
        openSpy.mockReturnValue(popup);
        const schema = createSchema();

        await schema.testConnection(schemaState);
        pgAdmin.Browser.notifier.confirm.mock.calls[0][2]();
        await schema.testConnection(schemaState);
        pgAdmin.Browser.notifier.confirm.mock.calls[1][2]();
        popup.location.pathname = '/oauth2/renewed';

        await waitFor(()=>{
          expect(pgAdmin.Browser.notifier.success).toHaveBeenCalled();
        });
        // Long enough for a second poll to have tested again.
        await new Promise((resolve)=>setTimeout(resolve, 1200));
        expect(networkMock.history.post.length).toBe(3);
      });

      it('says so when the pop-up is blocked', async ()=>{
        networkMock.onPost(url).reply(428, signInAgain);
        openSpy.mockReturnValue(null);

        await createSchema().testConnection(schemaState);
        pgAdmin.Browser.notifier.confirm.mock.calls[0][2]();

        expect(pgAdmin.Browser.notifier.error).toHaveBeenCalledWith(
          expect.stringContaining('blocked'));
        expect(networkMock.history.post.length).toBe(1);
      });
    });
  });
});
