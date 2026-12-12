/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import _ from 'lodash';
import SubscriptionSchema from '../../../pgadmin/browser/server_groups/servers/databases/subscriptions/static/js/subscription.ui';
import {genericBeforeEach, getCreateView, getEditView, getPropertiesView} from '../genericFunctions';

describe('SubscriptionSchema', () => {

  let schemaObj;
  let getInitData = ()=>Promise.resolve({});

  beforeEach(() => {
    schemaObj = new SubscriptionSchema(
      {
        getPublication: ()=>[],
        role: ()=>[],
      },
      {
        node_info: {
          connected: true,
          user: {id: 10, name: 'postgres', is_superuser: true, can_create_role: true, can_create_db: true},
          user_id: 1,
          username: 'postgres',
          version: 130005,
          server: {host: '127.0.0.1', port: 5432},
        },
      },
      {
        subowner : 'postgres'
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


  it('copy_data_after_refresh readonly', () => {
    let isReadonly = _.find(schemaObj.fields, (f)=>f.id=='copy_data_after_refresh').readonly;
    let status = isReadonly({host: '127.0.0.1', port : 5432});
    expect(status).toBe(true);
  });

  it('copy_data_after_refresh readonly', () => {
    let isReadonly = _.find(schemaObj.fields, (f)=>f.id=='copy_data_after_refresh').readonly;
    let status = isReadonly({refresh_pub : true});
    expect(status).toBe(false);
  });

  it('refresh_seq disabled unless enabled and not refreshing publication', () => {
    let disabled = _.find(schemaObj.fields, (f) => f.id == 'refresh_seq').disabled;
    expect(disabled({enabled: false})).toBe(true);
    expect(disabled({enabled: true, refresh_pub: true})).toBe(true);
    expect(disabled({enabled: true, refresh_pub: false})).toBe(false);
  });

  it('refresh_seq cleared when disabled', () => {
    let depChange = _.find(schemaObj.fields, (f) => f.id == 'refresh_seq').depChange;
    expect(depChange({enabled: false, refresh_seq: true})).toEqual({refresh_seq: false});
    expect(depChange({enabled: true, refresh_pub: true, refresh_seq: true})).toEqual({refresh_seq: false});
    expect(depChange({enabled: true, refresh_pub: false, refresh_seq: true})).toBeUndefined();
  });

  it('validate', () => {
    let state = {};
    let setError = jest.fn();

    state.host = null;
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('host', 'Either Host name or Address must be specified.');

    state.host = '127.0.0.1';
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('username', 'Username must be specified.');

    state.username = 'postgres';
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('port', 'Port must be specified.');

    state.port = 5432;
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('db', '\'Database\' cannot be empty.');

    state.db = 'postgres';
    schemaObj.validate(state, setError);
    expect(setError).toHaveBeenCalledWith('pub', 'Publication must be specified.');
  });

  it('validate with a foreign server', () => {
    let setError = jest.fn();
    let state = {server: 'fs1', host: '', username: '', port: null, db: null};

    expect(schemaObj.validate(state, setError)).toBe(true);
    expect(setError).toHaveBeenCalledWith('host', null);
    expect(setError).toHaveBeenCalledWith('db', null);
    expect(setError).toHaveBeenCalledWith('pub', 'Publication must be specified.');

    setError.mockClear();
    state.pub = ['pub1'];
    expect(schemaObj.validate(state, setError)).toBe(false);
  });

  it('foreign server disables the connection settings', () => {
    for(const id of ['host', 'port', 'db', 'username', 'password', 'connect_timeout', 'passfile', 'sslmode']) {
      let field = _.find(schemaObj.fields, (f)=>f.id==id);
      expect(field.disabled.call(schemaObj, {server: 'fs1'})).toBe(true);
      expect(field.disabled.call(schemaObj, {server: ''})).toBe(false);
    }
    let sslcert = _.find(schemaObj.fields, (f)=>f.id=='sslcert' && f.type=='file');
    expect(sslcert.disabled.call(schemaObj, {server: 'fs1', sslmode: 'require'})).toBe(true);
    expect(sslcert.disabled.call(schemaObj, {sslmode: 'require'})).toBe(false);
  });

  it('publications cannot be fetched through a foreign server', async () => {
    let pub = _.find(schemaObj.fields, (f)=>f.id=='pub');
    expect(pub.disabled.call(schemaObj, {server: 'fs1'})).toBe(false);
    await expect(
      pub.type({server: 'fs1'}).controlProps.getOptionsOnRefresh()
    ).rejects.toThrow('Publications cannot be fetched');
  });

  it('create slot is not tied to the local host with a foreign server', () => {
    let state = {host: schemaObj.node_info['node_info'].host,
      port: schemaObj.node_info['node_info'].port};
    expect(schemaObj.isSameDB(state)).toBe(true);
    state.server = 'fs1';
    expect(schemaObj.isSameDB(state)).toBe(false);
  });

  it('create slot keeps the user choice on its own change', () => {
    let createSlot = _.find(schemaObj.fields, (f)=>f.id=='create_slot');
    let state = {server: 'fs1', create_slot: false};
    createSlot.depChange(state, ['create_slot']);
    expect(state.create_slot).toBe(false);
    createSlot.depChange(state, ['server']);
    expect(state.create_slot).toBe(true);
  });

  it('PostgreSQL 19 options', () => {
    for(const id of ['server', 'retain_dead_tuples', 'max_retention_duration', 'retention_active', 'wal_receiver_timeout']) {
      expect(_.find(schemaObj.fields, (f)=>f.id==id).min_version).toBe(190000);
    }
  });
});
