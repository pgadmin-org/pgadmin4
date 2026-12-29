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
import { act, screen, waitFor } from '@testing-library/react';
import pgAdmin from 'sources/pgadmin';
import current_user from 'pgadmin.user_management.current_user';
import ServerSchema, { connectionStringToFields, getAuthMethodOptions, getConnectionParameters, getConnectionParametersForAuthMethod, passexecForServerCopy, sharingForServerCopy, starfleetConnectionParams } from '../../../pgadmin/browser/server_groups/servers/static/js/server.ui';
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

    // hostaddr in connection_params satisfies the host requirement.
    setError.mockClear();
    const hostaddrState = {
      gid: 1, host: '', username: 'postgres', port: 5432,
      connection_params: [{name: 'hostaddr', value: '127.0.0.1', keyword: 'hostaddr'}],
    };
    expect(schemaObj.validate(hostaddrState, setError)).toBe(false);
    expect(setError).toHaveBeenCalledWith('host', null);

    hostaddrState.connection_params = [{name: 'hostaddr', value: '   ', keyword: 'hostaddr'}];
    expect(schemaObj.validate(hostaddrState, setError)).toBe(true);
    expect(setError).toHaveBeenCalledWith('host', 'Either Host name or Service must be specified.');

    // With SSH tunneling enabled, hostaddr alone is not accepted.
    setError.mockClear();
    const sshHostaddrState = {
      gid: 1, host: '', username: 'postgres', port: 5432,
      use_ssh_tunnel: true, tunnel_host: 'bastion', tunnel_port: 22,
      tunnel_username: 'sshuser', tunnel_keep_alive: 0,
      connection_params: [{name: 'hostaddr', value: '192.0.2.10', keyword: 'hostaddr'}],
    };
    expect(schemaObj.validate(sshHostaddrState, setError)).toBe(true);
    expect(setError).toHaveBeenCalledWith('host', 'Either Host name or Service must be specified.');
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

  describe('connection string', ()=>{
    const row = (name, value)=>({name, value, keyword: name});

    describe('connectionStringToFields', ()=>{
      it('gives the dialog fields their values', ()=>{
        expect(connectionStringToFields({
          host: 'localhost', port: 5433, dbname: 'mydatabase', user: 'scott',
          password: 'tiger', service: 'svc',
        }, [], 'password')).toEqual({
          fields: {
            host: 'localhost', port: 5433, db: 'mydatabase', username: 'scott',
            password: 'tiger', service: 'svc',
          },
          connectionParams: [], ignored: [],
        });
      });

      it('leaves out what the string does not have', ()=>{
        expect(connectionStringToFields({host: 'h'}, undefined, 'password'))
          .toEqual({fields: {host: 'h'}, connectionParams: [], ignored: []});
      });

      it('replaces a parameter that is there and adds the others', ()=>{
        const current = [row('sslmode', 'prefer'), row('connect_timeout', 10)];
        const {connectionParams} = connectionStringToFields(
          {application_name: 'app', sslmode: 'require'}, current, 'password');
        expect(connectionParams).toEqual([
          row('sslmode', 'require'), row('connect_timeout', 10),
          row('application_name', 'app'),
        ]);
        expect(current[0].value).toBe('prefer');
      });

      it('turns a boolean parameter into a switch value', ()=>{
        expect(connectionStringToFields(
          {sslsni: '0', sslcompression: '1'}, [], 'password').connectionParams
        ).toEqual([row('sslsni', false), row('sslcompression', true)]);
      });

      it('reports the parameters the dialog does not offer', ()=>{
        const params = {oauth_issuer: 'https://idp', krbsrvname: 'pg', nosuch: 'x'};
        let res = connectionStringToFields(params, [], 'password');
        expect(res.connectionParams).toEqual([row('krbsrvname', 'pg')]);
        expect(res.ignored).toEqual(['oauth_issuer', 'nosuch']);

        res = connectionStringToFields(params, [], 'oauth_direct');
        expect(res.ignored).toEqual(['nosuch']);
      });
    });

    describe('in the dialog', ()=>{
      const url = '/browser/server/parse_connection_string/1/';
      const uri = 'postgresql://scott:tiger@db.example.com:5433/mydatabase?sslmode=require';
      const parsed = {
        user: 'scott', password: 'tiger', host: 'db.example.com', port: 5433,
        dbname: 'mydatabase', sslmode: 'require',
      };
      const fieldNames = ['host', 'port', 'db', 'username', 'password', 'service'];
      let networkMock, origNotifier;

      // A string is read after a delay, which can take a while on a busy machine.
      const waitForRead = (callback)=>waitFor(callback, {timeout: 5000});
      const input = (ctrl, name)=>ctrl.container.querySelector(`[name="${name}"]`);
      const save = ()=>screen.getByRole('button', {name: 'Save'});
      const useFields = (user)=>user.click(screen.getByRole('button', {name: 'Fields'}));
      const useString = (user)=>user.click(screen.getByRole('button', {name: 'Connection string'}));
      const paste = async (ctrl, user, text)=>{
        await user.clear(input(ctrl, 'new_connection_string'));
        await user.click(input(ctrl, 'new_connection_string'));
        await user.paste(text);
      };
      const param = (schema, name)=>_.find(schema.state.data.connection_params, {name})?.value;
      const open = async ()=>{
        const schema = new ServerSchema([{label: 'Servers', value: 1}], 0, {
          gid: 1, name: 'test', username: 'me',
        });
        const {ctrl, user} = await getCreateView(schema);
        await user.click(screen.getByRole('tab', {name: 'Connection'}));
        return {schema, ctrl, user};
      };

      beforeEach(()=>{
        networkMock = new MockAdapter(axios);
        origNotifier = pgAdmin.Browser.notifier;
        pgAdmin.Browser.notifier = {
          warningText: jest.fn(),
          success: jest.fn(),
          error: jest.fn(),
          pgNotifier: jest.fn(),
        };
      });

      afterEach(()=>{
        networkMock.restore();
        pgAdmin.Browser.notifier = origNotifier;
      });

      it('is only offered when creating a server', ()=>{
        const fields = createSchemaObject().fields;
        ['connect_using', 'new_connection_string'].forEach((id)=>{
          expect(_.find(fields, (f)=>f.id==id).mode).toEqual(['create']);
        });
        // The fields are there when viewing and editing one.
        fieldNames.forEach((id)=>{
          expect(_.find(fields, (f)=>f.id==id).visible({id: 1})).toBe(true);
        });
      });

      it('keeps initial focus on the host field when Fields is selected', async ()=>{
        const {ctrl, user} = await open();
        await waitFor(()=>{
          expect(document.activeElement).toBe(input(ctrl, 'host'));
        }, {timeout: 1000});

        // When Connection string is selected, returning to the tab focuses
        // the connection string input rather than the switch button.
        await useString(user);
        await user.click(screen.getByRole('tab', {name: 'General'}));
        await user.click(screen.getByRole('tab', {name: 'Connection'}));
        await waitFor(()=>{
          expect(document.activeElement).toBe(input(ctrl, 'new_connection_string'));
        }, {timeout: 1000});
      });

      it('shows either the fields or the connection string', async ()=>{
        const {ctrl, user} = await open();
        fieldNames.forEach((name)=>expect(input(ctrl, name)).toBeInTheDocument());
        expect(input(ctrl, 'new_connection_string')).toBeNull();

        await useString(user);
        fieldNames.forEach((name)=>expect(input(ctrl, name)).toBeNull());
        expect(input(ctrl, 'new_connection_string')).toBeInTheDocument();
        expect(screen.getByText('Connection string must be specified.')).toBeInTheDocument();
        expect(save()).toBeDisabled();
      });

      it('saves the values of the connection string', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: parsed});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        // Not before the string has been read.
        expect(save()).toBeDisabled();

        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(networkMock.history.post.length).toBe(1);
        expect(JSON.parse(networkMock.history.post[0].data))
          .toEqual({connection_string: uri});

        const data = schema.state.changes(true);
        expect(data).toEqual(expect.objectContaining({
          host: 'db.example.com', port: 5433, db: 'mydatabase',
          username: 'scott', password: 'tiger',
        }));
        expect(data).not.toHaveProperty('new_connection_string');
        expect(data.connection_params).toEqual([
          expect.objectContaining(row('sslmode', 'require')),
          expect.objectContaining(row('connect_timeout', 10)),
        ]);
        expect(pgAdmin.Browser.notifier.warningText).not.toHaveBeenCalled();
      });

      it('leaves the connection string out of Test Connection requests', async ()=>{
        const testUrl = '/browser/server/test_connection/1/';
        networkMock.onPost(url).reply(200, {success: 1, data: parsed});
        networkMock.onPost(testUrl).reply(200, {success: 1, info: 'Connection successful.'});
        const {ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(save()).toBeEnabled());

        await user.click(screen.getByRole('button', {name: 'Test Connection'}));
        await waitFor(()=>{
          expect(pgAdmin.Browser.notifier.success).toHaveBeenCalledWith('Connection successful.');
        });
        const testReq = networkMock.history.post.find((r)=>r.url == testUrl);
        const sent = JSON.parse(testReq.data);
        expect(sent).toEqual(expect.objectContaining({
          host: 'db.example.com', port: 5433, db: 'mydatabase',
          username: 'scott', password: 'tiger',
        }));
        expect(sent).not.toHaveProperty('new_connection_string');
      });

      it('shows its values when switching to the fields', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: parsed});
        const {ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await useFields(user);

        await waitForRead(()=>expect(input(ctrl, 'host')).toHaveValue('db.example.com'));
        expect(input(ctrl, 'port')).toHaveValue('5433');
        expect(input(ctrl, 'db')).toHaveValue('mydatabase');
        expect(input(ctrl, 'username')).toHaveValue('scott');
        expect(input(ctrl, 'password')).toHaveValue('tiger');
      });

      it('uses the string again after the fields were edited', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: parsed});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(save()).toBeEnabled());

        await useFields(user);
        await user.clear(input(ctrl, 'host'));
        await user.type(input(ctrl, 'host'), 'other');
        await useString(user);
        expect(save()).toBeDisabled();
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(schema.state.data.host).toBe('db.example.com');
      });

      it('keeps nothing of the previous string', async ()=>{
        networkMock.onPost(url).replyOnce(200, {success: 1, data: {
          ...parsed, application_name: 'app',
        }}).onPost(url).replyOnce(200, {success: 1, data: {host: 'other'}});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(param(schema, 'application_name')).toBe('app');

        await paste(ctrl, user, 'host=other');
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(schema.state.data).toEqual(expect.objectContaining({
          host: 'other', port: 5432, db: 'postgres', username: 'me',
        }));
        expect(schema.state.data.password).toBeUndefined();
        expect(param(schema, 'sslmode')).toBe('prefer');
        expect(param(schema, 'application_name')).toBeUndefined();
      });

      it('ignores an answer that comes after a reset', async ()=>{
        let answer;
        networkMock.onPost(url).reply(()=>new Promise((resolve)=>{
          answer = ()=>resolve([200, {success: 1, data: parsed}]);
        }));
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(answer).toBeDefined());
        act(()=>{
          schema.state.setUnpreparedData(['new_connection_string'], '');
          schema.state.setUnpreparedData(['connect_using'], 'fields');
        });
        await act(async ()=>{ answer(); await new Promise((r)=>setTimeout(r, 50)); });
        expect(schema.state.data.host).not.toBe('db.example.com');
        expect(param(schema, 'sslmode')).toBe('prefer');
      });

      it('does not overwrite what is typed in the fields during a slow read', async ()=>{
        let answer;
        networkMock.onPost(url).reply(()=>new Promise((resolve)=>{
          answer = ()=>resolve([200, {success: 1, data: parsed}]);
        }));
        const {ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(answer).toBeDefined());
        await useFields(user);
        await user.type(input(ctrl, 'host'), 'typed');
        await act(async ()=>{ answer(); await new Promise((r)=>setTimeout(r, 50)); });
        expect(input(ctrl, 'host')).toHaveValue('typed');
        expect(input(ctrl, 'username')).toHaveValue('me');
      });

      it('does not overwrite parameters edited in Fields mode during a slow read', async ()=>{
        let answer;
        networkMock.onPost(url).reply(()=>new Promise((resolve)=>{
          answer = ()=>resolve([200, {success: 1, data: parsed}]);
        }));
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(answer).toBeDefined());
        await useFields(user);
        act(()=>schema.state.setUnpreparedData(['connection_params'],
          schema.state.data.connection_params.map((r)=>(
            r.name == 'sslmode' ? {...r, value: 'verify-full'} : r))));
        await act(async ()=>{ answer(); await new Promise((r)=>setTimeout(r, 50)); });
        expect(param(schema, 'sslmode')).toBe('verify-full');
        expect(input(ctrl, 'host')).toHaveValue('');
      });

      it('keeps a parameter edited in string mode during a slow read without sticking', async ()=>{
        let answer;
        networkMock.onPost(url).reply(()=>new Promise((resolve)=>{
          answer = ()=>resolve([200, {success: 1, data: parsed}]);
        }));
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(answer).toBeDefined());
        act(()=>schema.state.setUnpreparedData(['connection_params'],
          schema.state.data.connection_params.map((r)=>(
            r.name == 'sslmode' ? {...r, value: 'verify-full'} : r))));
        await act(async ()=>{ answer(); });
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(schema.state.data.host).toBe('db.example.com');
        expect(param(schema, 'sslmode')).toBe('verify-full');
      });

      describe('a parameter set back by hand during a slow read', ()=>{
        const setParam = (schema, value)=>act(()=>schema.state.setUnpreparedData(
          ['connection_params'], schema.state.data.connection_params.map((r)=>(
            r.name == 'sslmode' ? {...r, value} : r))));
        const check = async (second)=>{
          let answer;
          networkMock.onPost(url).replyOnce(200, {success: 1, data: {
            host: 'a', sslmode: 'require',
          }}).onPost(url).replyOnce(()=>new Promise((resolve)=>{
            answer = ()=>resolve([200, {success: 1, data: second}]);
          }));
          const {schema, ctrl, user} = await open();
          await useString(user);
          await paste(ctrl, user, 'host=a sslmode=require');
          await waitForRead(()=>expect(save()).toBeEnabled());
          setParam(schema, 'verify-full');

          await paste(ctrl, user, 'host=b');
          await waitForRead(()=>expect(answer).toBeDefined());
          setParam(schema, 'require');
          await act(async ()=>{ answer(); });
          await waitForRead(()=>expect(schema.state.data.host).toBe('b'));
          expect(param(schema, 'sslmode')).toBe('require');
        };

        it('is kept when the string has it too', async ()=>{
          await check({host: 'b', sslmode: 'require'});
        });

        it('is kept when the string does not have it', async ()=>{
          await check({host: 'b'});
        });
      });

      it('keeps a parameter changed by hand when another string is used', async ()=>{
        networkMock.onPost(url).replyOnce(200, {success: 1, data: parsed})
          .onPost(url).replyOnce(200, {success: 1, data: {host: 'other'}});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, uri);
        await waitForRead(()=>expect(save()).toBeEnabled());
        act(()=>schema.state.setUnpreparedData(['connection_params'],
          schema.state.data.connection_params.map((r)=>(
            r.name == 'sslmode' ? {...r, value: 'verify-full'} : r))));

        await paste(ctrl, user, 'host=other');
        await waitForRead(()=>expect(schema.state.data.host).toBe('other'));
        expect(param(schema, 'sslmode')).toBe('verify-full');
      });

      it('does not restore parameters from before a Reset', async ()=>{
        networkMock.onPost(url).replyOnce(200, {success: 1, data: {
          host: 'a', sslmode: 'prefer',
        }}).onPost(url).replyOnce(200, {success: 1, data: {host: 'b'}});
        const {schema, ctrl, user} = await open();
        act(()=>schema.state.setUnpreparedData(['connection_params'],
          schema.state.data.connection_params.map((r)=>(
            r.name == 'sslmode' ? {...r, value: 'disable'} : r))));

        await useString(user);
        await paste(ctrl, user, 'host=a sslmode=prefer');
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(param(schema, 'sslmode')).toBe('prefer');

        await user.click(screen.getByRole('button', {name: 'Reset'}));
        await user.click(screen.getByRole('tab', {name: 'Connection'}));
        await useString(user);
        await paste(ctrl, user, 'host=b');
        await waitForRead(()=>expect(schema.state.data.host).toBe('b'));
        expect(param(schema, 'sslmode')).toBe('prefer');
      });

      it('accepts a connection string with hostaddr and no host', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: {
          hostaddr: '127.0.0.1', user: 'u',
        }});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, 'hostaddr=127.0.0.1 user=u');
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(schema.state.data.host).toBe('');
        expect(param(schema, 'hostaddr')).toBe('127.0.0.1');
      });

      it('requires a host for hostaddr-only strings when SSH tunneling is enabled', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: {
          hostaddr: '192.0.2.10', user: 'u',
        }});
        const {schema, ctrl, user} = await open();
        act(()=>{
          schema.state.setUnpreparedData(['use_ssh_tunnel'], true);
          schema.state.setUnpreparedData(['tunnel_host'], 'bastion');
          schema.state.setUnpreparedData(['tunnel_port'], 22);
          schema.state.setUnpreparedData(['tunnel_username'], 'sshuser');
        });
        await useString(user);
        await paste(ctrl, user, 'hostaddr=192.0.2.10 user=u');
        expect(await screen.findByText(
          'The connection string must specify a host when SSH tunneling is enabled.',
          {}, {timeout: 5000})).toBeInTheDocument();
        expect(save()).toBeDisabled();
      });

      it('explains when a connection string has no host, hostaddr, or service', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: {
          dbname: 'postgres', user: 'postgres',
        }});
        const {ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, 'dbname=postgres user=postgres');
        expect(await screen.findByText(
          'The connection string must specify a host, host address, or service.',
          {}, {timeout: 5000})).toBeInTheDocument();
        expect(save()).toBeDisabled();
      });

      it('reads the string again for another authentication method', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: {host: 'h', oauth_scope: 'openid'}});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, 'host=h oauth_scope=openid');
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(param(schema, 'oauth_scope')).toBeUndefined();

        const method = getAuthMethodOptions().find((o)=>
          getConnectionParametersForAuthMethod(o.value).some((p)=>p.value == 'oauth_scope'));
        act(()=>schema.state.setUnpreparedData(['auth_method'], method.value));
        await waitForRead(()=>expect(param(schema, 'oauth_scope')).toBe('openid'));
      });

      it('lets a service set the port and user name', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: {service: 'svc'}});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, 'service=svc');
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(schema.state.data).toEqual(expect.objectContaining({
          service: 'svc', port: null, username: null,
        }));
      });

      it('accepts a string longer than 255 characters', async ()=>{
        const {ctrl, user} = await open();
        const long = `postgresql://u:${'p'.repeat(400)}@h/d`;
        await useString(user);
        await paste(ctrl, user, long);
        expect(input(ctrl, 'new_connection_string')).toHaveValue(long);
      });

      it('still requires SSL for a pgEdge Starfleet host', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: {host: 'db-1.use2.pgedge.cloud'}});
        const {schema, ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, 'host=db-1.use2.pgedge.cloud');
        await waitForRead(()=>expect(save()).toBeEnabled());
        expect(param(schema, 'sslmode')).toBe('require');
      });

      it('names the parameters it ignored', async ()=>{
        networkMock.onPost(url).reply(200, {success: 1, data: {host: 'h', oauth_scope: 'openid'}});
        const {ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, 'host=h oauth_scope=openid');
        await waitForRead(()=>{
          expect(pgAdmin.Browser.notifier.warningText).toHaveBeenCalledWith(
            expect.stringContaining('oauth_scope'));
        });
      });

      it('shows why a string cannot be read, and does not save it', async ()=>{
        networkMock.onPost(url).reply(400,
          {success: 0, errormsg: 'The connection string could not be read'},
          {'content-type': 'application/json'});
        const {ctrl, user} = await open();
        await useString(user);
        await paste(ctrl, user, 'nonsense');

        expect(await screen.findByText('The connection string could not be read', {}, {timeout: 5000}))
          .toBeInTheDocument();
        expect(save()).toBeDisabled();
        await useFields(user);
        expect(input(ctrl, 'host')).toHaveValue('');
      });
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
