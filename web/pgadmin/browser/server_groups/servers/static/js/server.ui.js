/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import gettext from 'sources/gettext';
import _ from 'lodash';
import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import pgAdmin from 'sources/pgadmin';
import url_for from 'sources/url_for';
import getApiInstance, { parseApiError } from 'sources/api_instance';
import { openSignInAgain } from 'sources/helpers/signInAgain';
import NetworkCheckIcon from '@mui/icons-material/NetworkCheck';
import {default as supportedServers} from 'pgadmin.server.supported_servers';
import current_user from 'pgadmin.user_management.current_user';
import { isEmptyString } from 'sources/validators';
import VariableSchema from './variable.ui';
import { getRandomColor } from '../../../../../static/js/utils';

class TagsSchema extends BaseUISchema {
  get idAttribute() { return 'old_text'; }

  get baseFields() {
    return [
      {
        id: 'text', label: gettext('Text'), cell: 'text', group: null,
        mode: ['create', 'edit'], noEmpty: true, controlProps: {
          maxLength: 30,
        },
        disabled : this.top.isShared(this.top.origData),
      },
      {
        id: 'color', label: gettext('Color'), cell: 'color', group: null,
        mode: ['create', 'edit'], controlProps: {
          input: true,
        },
        disabled : this.top.isShared(this.top.origData),
      },
    ];
  }

  getNewData(data) {
    return {
      ...data,
      color: getRandomColor(),
    };
  }
}

// A copy of another user's shared server becomes the current user's own
// server, which cannot inherit a password exec command, so an inherited
// command becomes none. Free-text commands never apply in server mode.
export function passexecForServerCopy(d) {
  if (d.passexec_name === '__inherit__') {
    d.passexec_name = '__none__';
  }
  delete d.passexec_cmd;
  return d;
}

// Only an administrator can share a server, so a copy made by anyone else
// is not shared, and does not carry the shared user name.
export function sharingForServerCopy(d, user) {
  if (d?.shared && !user?.is_admin) {
    d.shared = false;
    d.shared_username = null;
  }
  return d;
}

export const AUTH_METHOD_PASSWORD = 'password';
export const AUTH_METHOD_OAUTH_DIRECT = 'oauth_direct';
export const AUTH_METHOD_OAUTH_EXCHANGE = 'oauth_exchange';
export const AUTH_METHOD_ENTRA = 'entra';

// Every method other than password authenticates with an access token.
export function isTokenAuthMethod(authMethod) {
  return Boolean(authMethod) && authMethod !== AUTH_METHOD_PASSWORD;
}

// The OAuth parameters only apply to the methods that send an OAuth token.
const OAUTH_METHOD_PARAMS = [
  'oauth_issuer', 'oauth_client_id', 'oauth_client_secret', 'oauth_scope',
];

export function isOAuthAuthMethod(authMethod) {
  return [AUTH_METHOD_OAUTH_DIRECT, AUTH_METHOD_OAUTH_EXCHANGE]
    .includes(authMethod);
}

// The connection parameters the server dialog offers for a server
// authentication method: the OAuth ones only for an OAuth method.
export function getConnectionParametersForAuthMethod(authMethod) {
  return getConnectionParameters().filter(
    (param)=>isOAuthAuthMethod(authMethod) ||
      !OAUTH_METHOD_PARAMS.includes(param.value)
  );
}

// The saved connection parameter rows that apply to a server authentication
// method: the OAuth ones only for an OAuth method. Returns the same array
// when nothing is dropped.
export function connectionParamsForAuthMethod(params, authMethod) {
  if (isOAuthAuthMethod(authMethod) || !Array.isArray(params)) {
    return params;
  }
  const kept = params.filter((p)=>!OAUTH_METHOD_PARAMS.includes(p.name));
  return kept.length == params.length ? params : kept;
}

// Entra is listed only when the backend reports it available: server mode,
// and the current login provider has On-Behalf-Of enabled.
export function getAuthMethodOptions() {
  const options = [
    {label: gettext('Password'), value: AUTH_METHOD_PASSWORD},
    {label: gettext('OAuth: pgAdmin login token'), value: AUTH_METHOD_OAUTH_DIRECT},
    {label: gettext('OAuth: token exchange'), value: AUTH_METHOD_OAUTH_EXCHANGE},
  ];
  if (pgAdmin.entra_obo_available) {
    options.push({label: gettext('Microsoft Entra ID'), value: AUTH_METHOD_ENTRA});
  }
  return options;
}

export function getConnectionParameters() {
  let conParams = [{
    'value': 'hostaddr', 'label': gettext('Host address'), 'vartype': 'string'
  }, {
    'value': 'passfile', 'label': gettext('Password file'), 'vartype': 'file'
  }, {
    'value': 'channel_binding', 'label': gettext('Channel binding'), 'vartype': 'enum',
    'enumvals': ['prefer', 'require', 'disable'],
    'min_server_version': '13'
  }, {
    'value': 'connect_timeout', 'label': gettext('Connection timeout (seconds)'), 'vartype': 'integer'
  }, {
    'value': 'client_encoding', 'label': gettext('Client encoding'), 'vartype': 'string'
  },  {
    'value': 'options', 'label': gettext('Options'), 'vartype': 'string'
  }, {
    'value': 'application_name', 'label': gettext('Application name'), 'vartype': 'string'
  }, {
    'value': 'fallback_application_name', 'label': gettext('Fallback application name'), 'vartype': 'string'
  }, {
    'value': 'keepalives', 'label': gettext('Keepalives'), 'vartype': 'integer'
  }, {
    'value': 'keepalives_idle', 'label': gettext('Keepalives idle (seconds)'), 'vartype': 'integer'
  }, {
    'value': 'keepalives_interval', 'label': gettext('Keepalives interval (seconds)'), 'vartype': 'integer'
  }, {
    'value': 'keepalives_count', 'label': gettext('Keepalives count'), 'vartype': 'integer'
  }, {
    'value': 'tcp_user_timeout', 'label': gettext('TCP user timeout (milliseconds)'), 'vartype': 'integer',
    'min_server_version': '12'
  },  {
    'value': 'tty', 'label': gettext('TTY'), 'vartype': 'string',
    'max_server_version': '13'
  }, {
    'value': 'replication', 'label': gettext('Replication'), 'vartype': 'enum',
    'enumvals': ['on', 'off', 'database'],
    'min_server_version': '11'
  }, {
    'value': 'gssencmode', 'label': gettext('GSS encmode'), 'vartype': 'enum',
    'enumvals': ['prefer', 'require', 'disable'],
    'min_server_version': '12'
  }, {
    'value': 'sslmode', 'label': gettext('SSL mode'), 'vartype': 'enum',
    'enumvals': ['allow', 'prefer', 'require', 'disable', 'verify-ca', 'verify-full']
  }, {
    'value': 'sslcompression', 'label': gettext('SSL compression?'), 'vartype': 'bool',
  }, {
    'value': 'sslcert', 'label': gettext('Client certificate'), 'vartype': 'file'
  }, {
    'value': 'sslkey', 'label': gettext('Client certificate key'), 'vartype': 'file'
  }, {
    'value': 'sslpassword', 'label': gettext('SSL password'), 'vartype': 'password',
    'min_server_version': '13'
  }, {
    'value': 'sslrootcert', 'label': gettext('Root certificate'), 'vartype': 'file'
  }, {
    'value': 'sslcrl', 'label': gettext('Certificate revocation list'), 'vartype': 'file',
  }, {
    'value': 'sslcrldir', 'label': gettext('Certificate revocation list directory'), 'vartype': 'file',
    'min_server_version': '14'
  }, {
    'value': 'sslsni', 'label': gettext('Server name indication'), 'vartype': 'bool',
    'min_server_version': '14'
  }, {
    'value': 'requirepeer', 'label': gettext('Require peer'), 'vartype': 'string',
  }, {
    'value': 'ssl_min_protocol_version', 'label': gettext('SSL min protocol version'),
    'vartype': 'enum', 'min_server_version': '13',
    'enumvals': ['TLSv1', 'TLSv1.1', 'TLSv1.2', 'TLSv1.3']
  }, {
    'value': 'ssl_max_protocol_version', 'label': gettext('SSL max protocol version'),
    'vartype': 'enum', 'min_server_version': '13',
    'enumvals': ['TLSv1', 'TLSv1.1', 'TLSv1.2', 'TLSv1.3']
  }, {
    'value': 'krbsrvname', 'label': gettext('Kerberos service name'), 'vartype': 'string',
  }, {
    'value': 'gsslib', 'label': gettext('GSS library'), 'vartype': 'string',
  }, {
    'value': 'target_session_attrs', 'label': gettext('Target session attribute'),
    'vartype': 'enum',
    'enumvals': ['any', 'read-write', 'read-only', 'primary', 'standby', 'prefer-standby']
  }, {
    'value': 'load_balance_hosts', 'label': gettext('Load balance hosts'),
    'vartype': 'enum', 'min_server_version': '16',
    'enumvals': ['disable', 'random']
  }, {
    'value': 'gssdelegation', 'label': gettext('GSS delegation?'), 'vartype': 'bool',
    'min_server_version': '16'
  }, {
    'value': 'require_auth', 'label': gettext('Require authentication'), 'vartype': 'string',
    'min_server_version': '16'
  }, {
    'value': 'sslnegotiation', 'label': gettext('SSL negotiation'),
    'vartype': 'enum', 'enumvals': ['postgres', 'direct'],
    'min_server_version': '17'
  }, {
    'value': 'sslkeylogfile', 'label': gettext('SSL Key Logfile'), 'vartype': 'file',
    'min_server_version': '18'
  }, {
    'value': 'min_protocol_version', 'label': gettext('Min protocol version'),
    'vartype': 'enum', 'min_server_version': '18',
    'enumvals': ['3.0', '3.2', 'latest']
  }, {
    'value': 'max_protocol_version', 'label': gettext('Max protocol version'),
    'vartype': 'enum', 'min_server_version': '18',
    'enumvals': ['3.0', '3.2', 'latest']
  }, {
    'value': 'oauth_issuer', 'label': gettext('OAuth issuer'), 'vartype': 'string',
    'min_server_version': '18'
  }, {
    'value': 'oauth_client_id', 'label': gettext('OAuth client id'), 'vartype': 'string',
    'min_server_version': '18'
  }, {
    'value': 'oauth_client_secret', 'label': gettext('OAuth client secret'), 'vartype': 'password',
    'min_server_version': '18'
  }, {
    'value': 'oauth_scope', 'label': gettext('OAuth scope'), 'vartype': 'string',
    'min_server_version': '18'
  }];

  conParams.sort(function (a, b) {
    return pgAdmin.natural_sort(a.value, b.value);
  });

  return conParams;
};

// pgEdge Starfleet endpoints never answer a connection without SSL, so with
// sslmode=prefer any failed SSL attempt (a wrong password, say) is retried
// without SSL and reported only as a timeout, hiding the real error.
const STARFLEET_HOST = /\.pgedge\.cloud\.?$/i;

export function starfleetConnectionParams(host, params) {
  if(!STARFLEET_HOST.test((host || '').trim())) {
    return;
  }
  params = params || [];
  const sslmode = _.find(params, (p)=>p.name == 'sslmode');
  if(sslmode && sslmode.value != 'prefer') {
    return;
  }
  const require = {'name': 'sslmode', 'value': 'require', 'keyword': 'sslmode'};
  return sslmode ?
    params.map((p)=>(p.name == 'sslmode' ? {...p, value: 'require'} : p)) :
    [require, ...params];
}

// How the connection details of a new server are entered.
export const CONNECT_USING_FIELDS = 'fields';
export const CONNECT_USING_STRING = 'connection_string';

// How long to wait after a change before a connection string is read.
const READ_CONNECTION_STRING_DELAY = 300;

// The libpq keywords that have a field of their own in the server dialog.
const CONNECTION_STRING_FIELDS = {
  host: 'host', port: 'port', dbname: 'db', user: 'username',
  password: 'password', service: 'service',
};

// Sort the parameters of a parsed connection string into the values of the
// dialog's own fields and the rows of the Parameters tab, where a parameter
// replaces the row it already has. A parameter the dialog does not offer for
// the authentication method is not used, and its name is returned in ignored.
export function connectionStringToFields(params, connectionParams, authMethod) {
  const available = _.keyBy(
    getConnectionParametersForAuthMethod(authMethod), 'value');
  const fields = {}, rows = [...(connectionParams || [])], ignored = [];

  _.forEach(params, (value, name)=>{
    if(name in CONNECTION_STRING_FIELDS) {
      fields[CONNECTION_STRING_FIELDS[name]] = value;
      return;
    }
    if(!available[name]) {
      ignored.push(name);
      return;
    }
    // libpq takes a boolean as 1 or 0, the dialog has a switch for it.
    if(available[name].vartype == 'bool') {
      value = value == '1';
    }
    const row = {name, value, keyword: name};
    const index = _.findIndex(rows, (r)=>r.name == name);
    if(index == -1) {
      rows.push(row);
    } else {
      rows[index] = row;
    }
  });

  return {fields, connectionParams: rows, ignored};
}

export default class ServerSchema extends BaseUISchema {
  constructor(serverGroupOptions=[], userId=0, initValues={}) {
    super({
      gid: undefined,
      id: undefined,
      name: '',
      bgcolor: '',
      fgcolor: '',
      host: '',
      port: 5432,
      db: 'postgres',
      username: current_user.name,
      role: null,
      connect_now: true,
      password: undefined,
      save_password: false,
      auth_method: AUTH_METHOD_PASSWORD,
      db_res: undefined,
      db_res_type: 'databases',
      passexec: undefined,
      passexec_name: pgAdmin.server_mode == 'True' ? '__none__' : undefined,
      passexec_expiration: undefined,
      service: undefined,
      shared_username: '',
      use_ssh_tunnel: false,
      tunnel_host: undefined,
      tunnel_port: 22,
      tunnel_username: undefined,
      tunnel_identity_file: undefined,
      tunnel_prompt_password: false,
      tunnel_password: undefined,
      tunnel_authentication: false,
      tunnel_keep_alive: 0,
      save_tunnel_password: false,
      connection_string: undefined,
      connect_using: CONNECT_USING_FIELDS,
      connection_params: [
        {'name': 'sslmode', 'value': 'prefer', 'keyword': 'sslmode'},
        {'name': 'connect_timeout', 'value': 10, 'keyword': 'connect_timeout'}],
      tags: [],
      ...initValues,
    });

    this.serverGroupOptions = serverGroupOptions;
    this.paramSchema = new VariableSchema(getConnectionParameters(), null, null, ['name', 'keyword', 'value']);
    // The variable types above cover every parameter, so a saved OAuth
    // parameter keeps its value editor; the names offered for a new row
    // follow the selected server authentication method.
    this.authMethod = AUTH_METHOD_PASSWORD;
    this.paramSchema.vnameOptions = ()=>getConnectionParametersForAuthMethod(this.authMethod);
    this.tagsSchema = new TagsSchema();
    this.userId = userId;
    _.bindAll(this, 'isShared', 'isUsingConnectionString', 'isUsingFields');
  }

  initialise(state) {
    this.authMethod = state.auth_method || AUTH_METHOD_PASSWORD;
    // Saved OAuth parameters of a server that does not use them are neither
    // shown nor sent.
    state.connection_params = connectionParamsForAuthMethod(
      state.connection_params, this.authMethod);
    this.paramSchema.setAllReadOnly(this.isConnected(state));
  }

  isShared(state) {
    return !this.isNew(state) && this.userId != current_user.id && state.shared;
  }

  isConnected(state) {
    return Boolean(state.connected);
  }

  isConnectedOrShared(state) {
    return this.isConnected(state) || this.isShared(state);
  }

  getFooterButtons(mode) {
    if(mode !== 'create') {
      return [];
    }
    return [{
      id: 'test-connection', label: gettext('Test Connection'),
      title: gettext('Check that a connection can be made with these details, without saving them.'),
      icon: NetworkCheckIcon,
      onClick: (schemaState)=>this.testConnection(schemaState),
    }];
  }

  // Ask the server to connect with the details entered so far and close
  // the connection again, then show the result. Nothing is saved.
  testConnection(schemaState) {
    const notifier = pgAdmin.Browser.notifier;
    if(this.testingConnection) {
      return Promise.resolve();
    }
    if(schemaState.errors?.name) {
      notifier.error(gettext('Correct the errors in the dialog before testing the connection.'));
      return Promise.resolve();
    }

    const data = schemaState.changes(true);
    const finish = ()=>{
      this.testingConnection = false;
      schemaState.setMessage('');
    };
    this.testingConnection = true;
    schemaState.setMessage(gettext('Testing connection...'));

    return getApiInstance().post(
      url_for('NODE-server.test_connection', {gid: data.gid}), data
    ).then(({data: res})=>{
      finish();
      notifier.success(res.info);
    }).catch((err)=>{
      finish();
      const result = err?.response?.data?.result;
      if(result?.sign_in_again) {
        this.offerSignInAgain(schemaState, result.errmsg);
        return;
      }
      notifier.pgNotifier('error', err, gettext('Connection failed'), (msg)=>{
        if(msg == 'CRYPTKEY_SET') {
          this.testConnection(schemaState);
        }
      });
    });
  }

  isUsingConnectionString(state) {
    return state.connect_using == CONNECT_USING_STRING;
  }

  isUsingFields(state) {
    return !this.isUsingConnectionString(state);
  }

  // Have the server read the connection string, with libpq, and put its
  // values in the dialog's own fields, which are what is tested and saved.
  // Only the last of several changes made in quick succession is read.
  async readConnectionString(state) {
    const connectionString = state.new_connection_string;
    const readId = this.lastReadId = _.uniqueId('read');
    const getSnapshot = (data)=>({
      ..._.pick(data, _.values(CONNECTION_STRING_FIELDS)),
      connection_params: data.connection_params,
    });
    const fieldsBefore = getSnapshot(state);
    // Do not undo a reset of the dialog, or edits made in Fields mode.
    const isOutdated = ()=>{
      const data = this.state.data;
      return this.lastReadId != readId ||
        data.new_connection_string != connectionString ||
        (this.isUsingFields(data) && !_.isEqual(getSnapshot(data), fieldsBefore));
    };

    await new Promise((resolve)=>setTimeout(resolve, READ_CONNECTION_STRING_DELAY));
    if(isOutdated()) return;

    const result = {connectionString};
    try {
      const {data: res} = await getApiInstance().post(
        url_for('NODE-server.parse_connection_string', {gid: this.state.data.gid}),
        {connection_string: connectionString}
      );
      if(isOutdated()) return;
      // Preserve parameter rows edited while the read was in flight without
      // skipping connection_string_result in connection-string mode.
      const currentParams = this.state.data.connection_params || [];
      const beforeParams = state.connection_params || [];
      const editedParams = _.uniq(
        _.map([...currentParams, ...beforeParams], 'name')
      ).filter((name)=>!(name in CONNECTION_STRING_FIELDS) && !_.isEqual(
        _.find(currentParams, {name}), _.find(beforeParams, {name})));
      this.applyConnectionString(_.omit(res.data, editedParams), editedParams);
    } catch (err) {
      if(isOutdated()) return;
      result.error = parseApiError(err);
    }
    this.state.setUnpreparedData(['connection_string_result'], result);
  }

  // Parameters named in keepParams were edited by hand while the string was
  // read, and are left as they are.
  applyConnectionString(params, keepParams=[]) {
    const data = this.state.data;
    // What the previous connection string set in the Parameters tab, kept in
    // form state so Reset clears it.
    const replacedParams = data.connection_string_replaced_params || {};
    // Undo what the previous connection string did to the parameters, other
    // than those changed since.
    const current = (data.connection_params || []).map((row)=>{
      if(keepParams.includes(row.name)) return row;
      const replaced = replacedParams[row.name];
      return replaced?.value === row.value ? replaced.original : row;
    }).filter(Boolean);
    const {fields, connectionParams, ignored} = connectionStringToFields(
      params, current, data.auth_method);

    const nextReplacedParams = {};
    _.difference(connectionParams, current).forEach((row)=>{
      nextReplacedParams[row.name] = {
        value: row.value, original: _.find(current, (r)=>r.name == row.name),
      };
    });
    this.state.setUnpreparedData(
      ['connection_string_replaced_params'], nextReplacedParams);

    // The parameters first, as a change of host may adjust them.
    this.state.setUnpreparedData(['connection_params'], connectionParams);
    _.forEach(CONNECTION_STRING_FIELDS, (id)=>{
      // What the string leaves out goes back to its default, except that a
      // service may set the port and user name.
      const useService = fields.service && ['port', 'username'].includes(id);
      this.state.setUnpreparedData(
        [id], fields[id] ?? (useService ? null : this.defaults[id]));
    });

    if(ignored.length > 0) {
      pgAdmin.Browser.notifier.warningText(gettext(
        'These connection string parameters are not available in this dialog and were ignored: %s',
        ignored.join(', ')));
    }
  }

  // A token method's identity provider needs the user to sign in again
  // before it gives a token. Ask first: the pop-up has to be opened from a
  // click, or the browser blocks it. Once the sign-in is done, test again.
  // A new sign-in stops waiting for an earlier one: they share the one
  // named pop-up, so both would otherwise test again.
  offerSignInAgain(schemaState, errmsg) {
    const notifier = pgAdmin.Browser.notifier;
    notifier.confirm(
      gettext('Sign in again'),
      gettext('You need to sign in again to test this connection.') +
        (errmsg ? '\n\n' + errmsg : ''),
      ()=>{
        this.stopSignIn?.();
        this.stopSignIn = openSignInAgain(()=>{
          this.stopSignIn = null;
          this.testConnection(schemaState);
        });
        if(!this.stopSignIn) {
          notifier.error(gettext('The sign-in window was blocked. Allow pop-ups for pgAdmin and try again.'));
        }
      },
      ()=>{/* Cancelled: nothing was tested. */},
      gettext('Sign in again'), gettext('Cancel'),
    );
  }

  get baseFields() {
    let obj = this;
    return [
      {
        id: 'id', label: gettext('ID'), type: 'int', group: null,
        mode: ['properties'],
      },{
        id: 'name', label: gettext('Name'), type: 'text', group: null,
        mode: ['properties', 'edit', 'create'], noEmpty: true,
        disabled: obj.isShared,
      },{
        id: 'gid', label: gettext('Server group'), type: 'select',
        options: obj.serverGroupOptions,
        mode: ['create', 'edit'],
        controlProps: { allowClear: false },
        disabled: obj.isShared,
      },
      {
        id: 'server_owner', label: gettext('Shared Server Owner'), type: 'text', mode: ['properties'],
        visible: function(state) {
          let serverOwner = obj.userId;
          return state.shared && serverOwner != current_user.id && pgAdmin.server_mode == 'True';
        },
      },
      {
        id: 'server_type', label: gettext('Server type'), type: 'select',
        mode: ['properties'], visible: obj.isConnected,
        options: supportedServers,
      }, {
        id: 'connected', label: gettext('Connected?'), type: 'switch',
        mode: ['properties'], group: gettext('Connection'),
      }, {
        id: 'version', label: gettext('Version'), type: 'text', group: null,
        mode: ['properties'], visible: obj.isConnected,
      },
      {
        id: 'bgcolor', label: gettext('Background'), type: 'color',
        group: null, mode: ['edit', 'create'],
        disabled: obj.isConnected, deps: ['fgcolor'], depChange: (state, source)=>{
          if(source[0] == 'fgcolor' && !state.bgcolor && state.fgcolor) {
            return {'bgcolor': '#ffffff'};
          }
        }
      },{
        id: 'fgcolor', label: gettext('Foreground'), type: 'color',
        group: null, mode: ['edit', 'create'], disabled: obj.isConnected,
      },
      {
        id: 'connect_now', label: gettext('Connect now?'), type: 'switch',
        group: null, mode: ['create'],
      },
      {
        id: 'shared', label: gettext('Shared?'), type: 'switch',
        mode: ['properties', 'create', 'edit'],
        readonly: function(state){
          let serverOwner = obj.userId;
          return !obj.isNew(state) && serverOwner != current_user.id;
        }, visible: function(){
          return current_user.is_admin && pgAdmin.server_mode == 'True';
        },
      },
      {
        id: 'shared_username', label: gettext('Shared Username'), type: 'text',
        controlProps: { maxLength: 64},
        mode: ['properties', 'create', 'edit'], deps: ['shared', 'username'],
        readonly: (s) => {
          return !(!this.origData.shared && s.shared);
        }, visible: ()=>{
          return current_user.is_admin && pgAdmin.server_mode == 'True';
        },
        depChange: (state, source, _topState, actionObj)=>{
          let ret = {};
          if(this.origData.shared) {
            return ret;
          }
          if(source == 'username' && actionObj.oldState.username == state.shared_username) {
            ret['shared_username'] = state.username;
          }
          if(source == 'shared') {
            if(state.shared) {
              ret['shared_username'] = state.username;
            } else {
              ret['shared_username'] = '';
            }
          }
          return ret;
        },
      },
      {
        id: 'comment', label: gettext('Comments'), type: 'multiline', group: null,
        mode: ['properties', 'edit', 'create'], disabled: obj.isShared,
      }, {
        id: 'connection_string', label: gettext('Connection String'), type: 'multiline',
        group: gettext('Connection'), mode: ['properties'], readonly: true,
      }, {
        id: 'connect_using', label: gettext('Connect using'), type: 'toggle',
        group: gettext('Connection'), mode: ['create'],
        options: [
          {'label': gettext('Fields'), value: CONNECT_USING_FIELDS},
          {'label': gettext('Connection string'), value: CONNECT_USING_STRING},
        ],
      }, {
        // Not connection_string: copying a server would fill that in.
        // Excluded so the raw string (including any password) is not sent in
        // Save or Test Connection requests.
        id: 'new_connection_string', label: gettext('Connection string'),
        type: 'multiline', group: gettext('Connection'), mode: ['create'],
        exclude: true, initialFocus: true,
        controlProps: {
          multiline: true,
          placeholder: 'postgresql://user:password@host:5432/database',
        },
        deps: ['connect_using', 'auth_method'],
        visible: obj.isUsingConnectionString,
        // Read it again, as the fields may have been edited since, and the
        // authentication method decides which parameters are available.
        depChange: ()=>({connection_string_result: undefined}),
        deferredDepChange: (state)=>{
          if(obj.isUsingConnectionString(state) &&
              !isEmptyString(state.new_connection_string?.trim())) {
            return obj.readConnectionString(state)
              .then(()=>()=>({}));
          }
        },
      }, {
        id: 'host', label: gettext('Host name/address'), type: 'text', group: gettext('Connection'),
        mode: ['properties', 'edit', 'create'], disabled: obj.isShared,
        visible: obj.isUsingFields, initialFocus: true,
        depChange: (state)=>{
          if(obj.origData.host != state.host && !obj.isNew(state) && state.connected){
            obj.informText = gettext(
              'To apply changes to the connection configuration, please disconnect from the server and then reconnect.'
            );
          } else {
            obj.informText = undefined;
          }
          if(obj.isNew(state)) {
            const params = starfleetConnectionParams(
              state.host, state.connection_params);
            if(params) {
              return {connection_params: params};
            }
          }
        }
      },
      {
        id: 'port', label: gettext('Port'), type: 'int', group: gettext('Connection'),
        mode: ['properties', 'edit', 'create'], min: 1, max: 65535, disabled: obj.isShared,
        visible: obj.isUsingFields,
        depChange: (state)=>{
          if(obj.origData.port != state.port && !obj.isNew(state) && state.connected){
            obj.informText = gettext(
              'To apply changes to the connection configuration, please disconnect from the server and then reconnect.'
            );
          } else {
            obj.informText = undefined;
          }
        }
      },{
        id: 'db', label: gettext('Maintenance database'), type: 'text', group: gettext('Connection'),
        mode: ['properties', 'edit', 'create'], readonly: obj.isConnectedOrShared,
        noEmpty: true, visible: obj.isUsingFields,
      },{
        id: 'username', label: gettext('Username'), type: 'text', group: gettext('Connection'),
        mode: ['properties', 'edit', 'create'], visible: obj.isUsingFields,
        depChange: (state)=>{
          if(obj.origData.username != state.username && !obj.isNew(state) && state.connected){
            obj.informText = gettext(
              'To apply changes to the connection configuration, please disconnect from the server and then reconnect.'
            );
          } else {
            obj.informText = undefined;
          }
        }
      },{
        id: 'auth_method', label: gettext('Authentication method'), type: 'select',
        group: gettext('Connection'), mode: ['properties', 'edit', 'create'],
        options: getAuthMethodOptions(), controlProps: {allowClear: false},
        readonly: obj.isConnected,
        helpMessage: gettext('How pgAdmin authenticates to the server. The OAuth methods use your pgAdmin OAuth2 login; the OAuth methods other than Microsoft Entra ID need PostgreSQL 18 or later.'),
        depChange: (state)=>{
          obj.authMethod = state.auth_method;
          const changes = {};
          // Kerberos cannot be combined with a token method.
          if (isTokenAuthMethod(state.auth_method) && state.kerberos_conn) {
            changes.kerberos_conn = false;
          }
          // The OAuth parameters only apply to the OAuth methods.
          const params = connectionParamsForAuthMethod(
            state.connection_params, state.auth_method);
          if (params !== state.connection_params) {
            changes.connection_params = params;
          }
          // A non-owner opts in to a token method for the endpoint this
          // dialog shows; the server refuses it if the owner changed it.
          if (obj.isShared(state)) {
            changes.checked_endpoint = isTokenAuthMethod(state.auth_method) ?
              state.endpoint_hash : undefined;
          }
          if (!_.isEmpty(changes)) {
            return changes;
          }
        },
      },{
        // Sent only when a non-owner selects a token method (see above).
        id: 'checked_endpoint', type: 'text', visible: false,
        mode: ['edit'],
      },{
        id: 'kerberos_conn', label: gettext('Kerberos authentication?'), type: 'switch',
        group: gettext('Connection'), deps: ['auth_method'],
        disabled: function(state) {
          return obj.isShared(state) || isTokenAuthMethod(state.auth_method);
        },
      },{
        id: 'gss_authenticated', label: gettext('GSS authenticated?'), type: 'switch',
        group: gettext('Connection'), mode: ['properties'], visible: obj.isConnected,
      },{
        id: 'gss_encrypted', label: gettext('GSS encrypted?'), type: 'switch',
        group: gettext('Connection'), mode: ['properties'], visible: obj.isConnected,
      },{
        id: 'password', label: gettext('Password'), type: 'password',
        group: gettext('Connection'),
        mode: ['create', 'edit'], visible: obj.isUsingFields,
        deps: ['kerberos_conn', 'save_password', 'auth_method'],
        controlProps: {
          maxLength: null,
          autoComplete: 'new-password'
        },
        readonly: function(state) {
          if (obj.isNew())
            return false;
          return state.connected || !state.save_password;
        },
        disabled: function(state) {
          return state.kerberos_conn || isTokenAuthMethod(state.auth_method);
        },
        helpMessage: gettext('In edit mode the password field is enabled only if Save Password is set to true.')
      },{
        id: 'save_password', label: gettext('Save password?'),
        type: 'switch', group: gettext('Connection'), mode: ['create', 'edit'],
        deps: ['kerberos_conn', 'auth_method'],
        readonly: function(state) {
          return state.connected;
        },
        disabled: function(state) {
          return !current_user.allow_save_password || state.kerberos_conn ||
            isTokenAuthMethod(state.auth_method);
        },
      },{
        id: 'role', label: gettext('Role'), type: 'text', group: gettext('Connection'),
        mode: ['properties', 'edit', 'create'], readonly: obj.isConnected,
      },{
        id: 'service', label: gettext('Service'), type: 'text',
        mode: ['properties', 'edit', 'create'], readonly: obj.isConnectedOrShared,
        group: gettext('Connection'), visible: obj.isUsingFields,
      }, {
        id: 'connection_params', label: gettext('Connection Parameters'),
        type: 'collection', group: gettext('Parameters'),
        schema: this.paramSchema, mode: ['edit', 'create'], uniqueCol: ['name'],
        canAdd: (state)=> !obj.isConnected(state), canEdit: false,
        canDelete: (state)=> !obj.isConnected(state),
      }, {
        id: 'use_ssh_tunnel', label: gettext('Use SSH tunneling'), type: 'switch',
        mode: ['properties', 'edit', 'create'], group: gettext('SSH Tunnel'),
        disabled: function() {
          return !pgAdmin.Browser.utils.support_ssh_tunnel;
        },
        readonly: obj.isConnected,
      },{
        id: 'tunnel_host', label: gettext('Tunnel host'), type: 'text', group: gettext('SSH Tunnel'),
        mode: ['properties', 'edit', 'create'], deps: ['use_ssh_tunnel'],
        disabled: function(state) {
          return !state.use_ssh_tunnel;
        },
        readonly: obj.isConnected,
      },{
        id: 'tunnel_port', label: gettext('Tunnel port'), type: 'int', group: gettext('SSH Tunnel'),
        mode: ['properties', 'edit', 'create'], deps: ['use_ssh_tunnel'], max: 65535,
        disabled: function(state) {
          return !state.use_ssh_tunnel;
        },
        readonly: obj.isConnected,
      },{
        id: 'tunnel_username', label: gettext('Username'), type: 'text', group: gettext('SSH Tunnel'),
        mode: ['properties', 'edit', 'create'], deps: ['use_ssh_tunnel'],
        disabled: function(state) {
          return !state.use_ssh_tunnel;
        },
        readonly: obj.isConnected,
      },{
        id: 'tunnel_authentication', label: gettext('Authentication'), type: 'toggle',
        mode: ['properties', 'edit', 'create'], group: gettext('SSH Tunnel'),
        options: [
          {'label': gettext('Password'), value: false},
          {'label': gettext('Identity file'), value: true},
        ],
        disabled: function(state) {
          return !state.use_ssh_tunnel;
        },
        readonly: obj.isConnected,
      },
      {
        id: 'tunnel_identity_file', label: gettext('Identity file'), type: 'file',
        group: gettext('SSH Tunnel'), mode: ['properties', 'edit', 'create'],
        controlProps: {
          dialogType: 'select_file', dialogPurpose: 'ssh_identity', supportedTypes: ['*'],
        },
        deps: ['tunnel_authentication', 'use_ssh_tunnel'],
        depChange: (state)=>{
          if (!state.tunnel_authentication && state.tunnel_identity_file) {
            return {tunnel_identity_file: null};
          }
        },
        disabled: function(state) {
          return !state.tunnel_authentication || !state.use_ssh_tunnel;
        },
      },
      {
        id: 'tunnel_password', label: gettext('Password'), type: 'password',
        group: gettext('SSH Tunnel'), mode: ['create'],
        deps: ['use_ssh_tunnel'],
        disabled: function(state) {
          return !state.use_ssh_tunnel;
        },
        controlProps: {
          maxLength: null
        },
        readonly: obj.isConnected,
      },
      {
        id: 'tunnel_prompt_password',
        label: gettext('Prompt for identity file password?'),
        type: 'switch', group: gettext('SSH Tunnel'), mode: ['properties', 'edit', 'create'],
        deps: ['tunnel_authentication', 'use_ssh_tunnel'],
        depChange: (state)=>{
          if (!state.tunnel_authentication) {
            return {tunnel_prompt_password: false};
          }
        },
        disabled: function(state) {
          return !state.tunnel_authentication || !state.use_ssh_tunnel;
        },
        helpMessage: gettext('Enable to be prompted for the identity file\'s passphrase at connection time, if the file is passphrase-protected. This setting applies only to identity-file authentication. When using password authentication for the SSH tunnel, leave the SSH password field empty to be prompted on connection.')
      },
      {
        id: 'save_tunnel_password', label: gettext('Save password?'),
        type: 'switch', group: gettext('SSH Tunnel'), mode: ['create'],
        deps: ['connect_now', 'use_ssh_tunnel'],
        visible: function(state) {
          return state.connect_now && obj.isNew(state);
        },
        disabled: function(state) {
          return (!current_user.allow_save_tunnel_password || !state.use_ssh_tunnel);
        },
      },
      {
        id: 'tunnel_keep_alive', label: gettext('Keep alive (seconds)'),
        type: 'int', group: gettext('SSH Tunnel'), min: 0,
        mode: ['properties', 'edit', 'create'], deps: ['use_ssh_tunnel'],
        disabled: function(state) {
          return !state.use_ssh_tunnel;
        },
        readonly: obj.isConnected,
      },
      {
        id: 'db_res_type', label: gettext('DB restriction type'), type: 'toggle',
        mode: ['properties', 'edit', 'create'], group: gettext('Advanced'),
        options: [
          {'label': gettext('Databases'), value: 'databases'},
          {'label': gettext('SQL'), value: 'sql'},
        ],
        readonly: obj.isConnectedOrShared,
        depChange: ()=>{
          return {
            db_res: null,
          };
        }
      },
      {
        id: 'db_res', label: gettext('DB restriction'), group: gettext('Advanced'),
        mode: ['properties', 'edit', 'create'], readonly: obj.isConnectedOrShared,
        deps: ['db_res_type'],
        type: (state) => {
          if (state.db_res_type == 'databases') {
            return {
              type: 'select',
              options: [],
              controlProps: {
                multiple: true,
                allowClear: false,
                creatable: true,
                noDropdown: true,
                placeholder: 'Specify the databases to be restrict...'
              }
            };
          } else {
            return {
              type: 'sql',
            };
          }
        },
      },
      {
        id: 'passexec_cmd', label: gettext('Password exec command'), type: 'text',
        group: gettext('Advanced'), controlProps: {maxLength: null},
        mode: ['properties', 'edit', 'create'],
        visible: () => pgAdmin.server_mode != 'True',
        helpMessage: gettext('The server hostname, port, and username can be passed as variables by using the placeholders %HOSTNAME%, %PORT%, and %USERNAME%, which will be replaced with the corresponding server connection information.')
      },
      {
        id: 'passexec_name', label: gettext('Password exec command'),
        group: gettext('Advanced'),
        mode: ['properties', 'edit', 'create'],
        controlProps: {allowClear: false},
        visible: () => pgAdmin.server_mode == 'True' &&
          (pgAdmin.server_passexec_commands || []).length > 0,
        type: (state) => {
          let options = [{label: gettext('None'), value: '__none__'}];
          // Only a non-owner of a shared server can inherit the owner's command.
          if (obj.isShared(state)) {
            options.unshift({label: gettext('Inherit from owner'), value: '__inherit__'});
          }
          (pgAdmin.server_passexec_commands || []).forEach((name) => {
            options.push({label: name, value: name});
          });
          return {type: 'select', options: options};
        },
        helpMessage: gettext('The command is chosen from those configured by the administrator. The server hostname, port, username and maintenance database, your pgAdmin username and authentication source, and the server id, owner, server group and whether it is shared with you, are passed to it in the PGADMIN_PASSEXEC_* environment variables.')
      },
      {
        id: 'passexec_expiration', label: gettext('Password exec expiration (seconds)'), type: 'int',
        group: gettext('Advanced'),
        mode: ['properties', 'edit', 'create'],
        visible: () => pgAdmin.server_mode != 'True' ||
          (pgAdmin.server_passexec_commands || []).length > 0,
        disabled: function(state) {
          if (pgAdmin.server_mode == 'True') {
            return !state.passexec_name ||
              ['__none__', '__inherit__'].includes(state.passexec_name);
          }
          return isEmptyString(state.passexec_cmd);
        },
      },
      {
        id: 'prepare_threshold', label: gettext('Prepare threshold'), type: 'int',
        group: gettext('Advanced'), disabled: obj.isShared,
        mode: ['properties', 'edit', 'create'],
        helpMessageMode: ['edit', 'create'],
        helpMessage: gettext('If it is set to 0, every query is prepared the first time it is executed. If it is set to blank, prepared statements are disabled on the connection.')
      },
      {
        id: 'post_connection_sql', label: gettext('Post Connection SQL'),
        group: gettext('Post Connection SQL'),
        mode: ['properties', 'edit', 'create'],
        type: 'sql', isFullTab: true,
        readonly: obj.isConnected,
        helpMessage: gettext('Any query specified in the control below will be executed with autocommit mode enabled for each connection to any database on this server.'),
      },
      {
        id: 'tags', label: gettext('Tags'),
        type: 'collection', group: gettext('Tags'), disabled: obj.isShared,
        schema: this.tagsSchema, mode: ['edit', 'create'], uniqueCol: ['text'],
        canAdd: true, canEdit: false, canDelete: true, maxCount: pgAdmin.Browser.utils.max_server_tags_allowed,
      },
    ];
  }

  validate(state, setError) {
    let errmsg = null;

    if(isEmptyString(state.gid)) {
      errmsg = gettext('Server group must be specified.');
      setError('gid', errmsg);
      return true;
    } else {
      setError('gid', null);
    }

    if (this.isUsingConnectionString(state)) {
      const connectionString = state.new_connection_string;
      const result = state.connection_string_result;
      errmsg = null;
      if(isEmptyString(connectionString?.trim())) {
        errmsg = gettext('Connection string must be specified.');
      } else if(result?.connectionString != connectionString) {
        // The fields do not have its values yet.
        errmsg = gettext('Reading the connection string...');
      } else {
        errmsg = result.error;
      }
      if(errmsg) {
        setError('new_connection_string', errmsg);
        return true;
      }
    }
    setError('new_connection_string', null);

    if (isEmptyString(state.service)) {
      // SSH tunneling forwards to state.host and ignores hostaddr.
      const hostaddr = state.use_ssh_tunnel ? null :
        _.find(state.connection_params, (p)=>p.name == 'hostaddr')?.value;
      if(isEmptyString(state.host) && isEmptyString(hostaddr)) {
        if (this.isUsingConnectionString(state)) {
          setError(
            'new_connection_string',
            state.use_ssh_tunnel ?
              gettext('The connection string must specify a host when SSH tunneling is enabled.') :
              gettext('The connection string must specify a host, host address, or service.')
          );
        } else {
          setError('host', gettext('Either Host name or Service must be specified.'));
        }
        return true;
      } else {
        setError('host', null);
      }

      /* Hostname, IP address validate */
      if (state.host) {
        // Check for leading and trailing spaces.
        if (/(^\s)|(\s$)/.test(state.host)){
          errmsg = gettext('Host name must be valid hostname or IPv4 or IPv6 address.');
          setError('host', errmsg);
          return true;
        } else {
          setError('host', null);
        }
      }

      if(isEmptyString(state.username)) {
        errmsg = gettext('Username must be specified.');
        setError('username', errmsg);
        return true;
      } else {
        setError('username', null);
      }

      if(isEmptyString(state.port)) {
        errmsg = gettext('Port must be specified.');
        setError('port', errmsg);
        return true;
      } else {
        setError('port', null);
      }
    } else {
      _.each(['host', 'db', 'username', 'port'], (item) => {
        setError(item, null);
      });
    }

    if (state.use_ssh_tunnel) {
      if(isEmptyString(state.tunnel_host)) {
        errmsg = gettext('SSH Tunnel host must be specified.');
        setError('tunnel_host', errmsg);
        return true;
      } else {
        setError('tunnel_host', null);
      }

      if(isEmptyString(state.tunnel_port)) {
        errmsg = gettext('SSH Tunnel port must be specified.');
        setError('tunnel_port', errmsg);
        return true;
      } else {
        setError('tunnel_port', null);
      }

      if(isEmptyString(state.tunnel_username)) {
        errmsg = gettext('SSH Tunnel username must be specified.');
        setError('tunnel_username', errmsg);
        return true;
      } else {
        setError('tunnel_username', null);
      }

      if (state.tunnel_authentication) {
        if(isEmptyString(state.tunnel_identity_file)) {
          errmsg = gettext('SSH Tunnel identity file must be specified.');
          setError('tunnel_identity_file', errmsg);
          return true;
        } else {
          setError('tunnel_identity_file', null);
        }
      }

      if(isEmptyString(state.tunnel_keep_alive)) {
        errmsg = gettext('Keep alive must be specified. Specify 0 for no keep alive.');
        setError('tunnel_keep_alive', errmsg);
        return true;
      } else {
        setError('tunnel_keep_alive', null);
      }
    }

    // A token is only sent to a server whose identity is verified.
    if (isTokenAuthMethod(state.auth_method)) {
      const sslmode = _.find(state.connection_params, (p)=>p.name == 'sslmode');
      if (sslmode?.value !== 'verify-full') {
        setError('auth_method', gettext('This authentication method requires the connection parameter SSL mode to be verify-full.'));
        return true;
      }
    }
    setError('auth_method', null);
    return false;
  }
}
