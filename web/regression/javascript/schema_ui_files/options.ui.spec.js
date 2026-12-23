/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import OptionsSchema, { isSecretOptionName } from '../../../pgadmin/browser/server_groups/servers/static/js/options.ui';
import UserMappingSchema from '../../../pgadmin/browser/server_groups/servers/databases/foreign_data_wrappers/foreign_servers/user_mappings/static/js/user_mapping.ui';

describe('isSecretOptionName', ()=>{
  it('is true for names of secrets', ()=>{
    ['password', 'PASSWORD', 'passwd', 'sslpassword', 'db_password', 'passphrase',
      'secret', 'client_secret', 'token', 'auth-token', 'private_key', 'privatekey',
      'api_key', 'apikey', 'pwd', ' password ', 'odbc_PWD', 'secret_key', 'secretkey',
      'access_key', 'aws_secret_access_key'].forEach((name)=>{
      expect(isSecretOptionName(name)).toBe(true);
    });
  });

  it('is false for other names', ()=>{
    // password_required is a flag of postgres_fdw, sslkey is a file name.
    ['user', 'password_required', 'sslkey', 'sslmode', 'host', 'dbname', 'key',
      'secret_name', 'pwdfile', 'api_key_id', 'access_key_id', '', undefined, null, 5].forEach((name)=>{
      expect(isSecretOptionName(name)).toBe(false);
    });
  });
});

describe('OptionsSchema', ()=>{
  const valueField = (schema)=>schema.baseFields.find((f)=>f.id == schema.valueID);

  it('shows every value as text by default', ()=>{
    const schema = new OptionsSchema('umoption', 'umvalue');
    expect(valueField(schema).cell).toBe('text');
  });

  it('hides the value of a secret when asked to', ()=>{
    const schema = new OptionsSchema('umoption', 'umvalue', true);
    const cell = valueField(schema).cell;
    expect(cell({umoption: 'password', umvalue: 'x'})).toEqual({
      cell: 'password',
      controlProps: {maxLength: null, autoComplete: 'new-password'},
    });
    expect(cell({umoption: 'user', umvalue: 'x'})).toEqual({cell: 'text'});
    expect(cell({umoption: 'password_required', umvalue: 'false'})).toEqual({cell: 'text'});
    expect(cell({umoption: undefined})).toEqual({cell: 'text'});
    expect(cell(undefined)).toEqual({cell: 'text'});
  });

  it('follows the option name in the same row', ()=>{
    const schema = new OptionsSchema('umoption', 'umvalue', true);
    const cell = valueField(schema).cell;
    const row = {umoption: 'user', umvalue: 'x'};
    expect(cell(row)).toEqual({cell: 'text'});
    row.umoption = 'password';
    expect(cell(row).cell).toBe('password');
  });

  it('re-evaluates the value cell when the option name changes', ()=>{
    expect(valueField(new OptionsSchema('umoption', 'umvalue', true)).deps)
      .toEqual(['umoption']);
    // Without masking the field is left as it was.
    expect(valueField(new OptionsSchema('umoption', 'umvalue')).deps).toBeUndefined();
  });

  it('is off for the other dialogs that list options', ()=>{
    expect(new OptionsSchema('fsrvoption', 'fsrvvalue').maskSecrets).toBe(false);
  });
});

describe('UserMappingSchema options', ()=>{
  it('hides the values of secrets', ()=>{
    const schema = new UserMappingSchema({role: []}, {});
    const field = schema.baseFields.find((f)=>f.id == 'umoptions');
    expect(field.schema.maskSecrets).toBe(true);
  });
});
