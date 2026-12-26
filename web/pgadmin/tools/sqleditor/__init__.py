##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A blueprint module implementing the sqleditor frame."""
import codecs
import copy
import os
import pickle
import re
import secrets
from urllib.parse import quote as url_quote, unquote
from threading import Lock
from io import BytesIO
import threading
import math

import json

from sqlalchemy import or_

import config
from config import PG_DEFAULT_DRIVER, ALLOW_SAVE_PASSWORD
from werkzeug.user_agent import UserAgent
from flask import Response, url_for, render_template, session, current_app, \
    send_file
from flask import request
from flask_babel import gettext
from pgadmin.tools.sqleditor.utils.query_tool_connection_check \
    import query_tool_connection_check, connect_as_transaction_user
from pgadmin.user_login_check import pga_login_required
from flask_security import current_user, permissions_required
from pgadmin.misc.file_manager import Filemanager
from pgadmin.tools.sqleditor.command import QueryToolCommand, ObjectRegistry, \
    SQLFilter
from pgadmin.tools.sqleditor.utils.constant_definition import ASYNC_OK, \
    ASYNC_EXECUTION_ABORTED, \
    CONNECTION_STATUS_MESSAGE_MAPPING, TX_STATUS_INERROR
from pgadmin.tools.sqleditor.utils.start_running_query import StartRunningQuery
from pgadmin.tools.sqleditor.utils.update_session_grid_transaction import \
    update_session_grid_transaction
from pgadmin.utils import PgAdminModule
from pgadmin.utils import get_storage_directory, str_to_bool
from pgadmin.utils.ajax import make_json_response, bad_request, \
    success_return, internal_server_error, service_unavailable, gone
from pgadmin.utils.driver import get_driver, new_conn_id, \
    release_conn_by_id
from pgadmin.utils.driver.abstract import BaseDriver
from pgadmin.utils.crypto import encrypt
from pgadmin.utils.master_password import get_crypt_key
from pgadmin.utils.auth_method import is_token_auth_method
from pgadmin.utils.token_auth import sign_in_again_response
from pgadmin.utils.exception import ConnectionLost, SSHTunnelConnectionLost, \
    CryptKeyMissing, ExecuteError, ObjectGone
from pgadmin.browser.utils import underscore_escape
from pgadmin.utils.menu import MenuItem
from pgadmin.utils.csrf import pgCSRFProtect
from pgadmin.utils.sqlautocomplete.autocomplete import SQLAutoComplete
from pgadmin.tools.sqleditor.utils.query_tool_preferences import \
    register_query_tool_preferences, get_display_bytea_as_hex, \
    are_multi_result_sets_editable
from pgadmin.tools.sqleditor.utils.editable_result_set import \
    EditableResultSet
from pgadmin.tools.sqleditor.utils.filter_dialog import FilterDialog
from pgadmin.tools.sqleditor.utils.query_history import QueryHistory
from pgadmin.tools.sqleditor.utils.macros import get_macros, \
    get_user_macros, set_macros
from pgadmin.utils.constants import MIMETYPE_APP_JS, \
    SERVER_CONNECTION_CLOSED, ERROR_MSG_TRANS_ID_NOT_FOUND, \
    ERROR_FETCHING_DATA, MY_STORAGE, ACCESS_DENIED_MESSAGE, \
    ERROR_MSG_FAIL_TO_PROMOTE_QT
from pgadmin.model import Server, ServerGroup
from pgadmin.utils.server_access import get_server, \
    get_server_groups_for_user, get_user_server_query
from pgadmin.tools.schema_diff.node_registry import SchemaDiffRegistry
from pgadmin.settings import get_setting
from pgadmin.utils.preferences import Preferences
from pgadmin.tools.sqleditor.utils.apply_explain_plan_wrapper import \
    get_explain_query_length
from pgadmin.tools.user_management.PgAdminPermissions import AllPermissionTypes
from pgadmin.browser.server_groups.servers.utils import \
    convert_connection_parameter, get_db_disp_restriction
from pgadmin.misc.workspaces import check_and_delete_adhoc_server
from pgadmin.utils.driver.psycopg3.typecast import \
    register_binary_data_typecasters, register_binary_typecasters

MODULE_NAME = 'sqleditor'
TRANSACTION_STATUS_CHECK_FAILED = gettext("Transaction status check failed.")
_NODES_SQL = 'nodes.sql'
# Rows fetched per batch when saving results to a file. Every fetch runs in a
# fresh asyncio event loop, and on Windows each new loop opens a loopback TCP
# socket pair, so ten-row batches meant tens of thousands of short-lived
# sockets for a large result; that is the likely cause of downloads stalling
# part-way through on Windows (#9915).
DOWNLOAD_BATCH_SIZE = 2000
# Highest row limit of the Query Tool, as libpq takes it as a C int.
MAX_ROW_LIMIT = 2 ** 31 - 1
sqleditor_close_session_lock = Lock()
# Query Tool connection ids. A prefix keeps a newly chosen id from matching
# a numeric id that another tool still generates, or a numeric entry left in
# the connection manager. The suffix is a UUID4 in hex, so two Query Tool
# connections cannot pick the same id either. Transaction ids stay numeric.
_CONN_ID_PREFIX = 'qt_'
_CONN_ID_AC_PREFIX = 'qtac_'
# SQLAutoComplete objects, keyed by _auto_complete_key(). Each one holds a
# live connection belonging to the session that created it, so the key must
# include the session as well as the client-chosen transaction id; otherwise
# another session using the same id would be given someone else's connection.
auto_complete_objects = dict()


def _auto_complete_key(trans_id):
    """
    Return the key for the current session's SQLAutoComplete object for the
    given transaction id. Connection managers are held per session (see
    connection_manager() in the driver), so the cache is scoped the same way.
    """
    return session.sid, int(trans_id)


def _release_session_auto_complete(session_id):
    """
    Drop every SQLAutoComplete object belonging to the given session. Called
    by the driver when it releases the connections of a session that has
    expired without logging out, as their connections are no longer usable.
    """
    for key in [k for k in list(auto_complete_objects)
                if k[0] == session_id]:
        auto_complete_objects.pop(key, None)


BaseDriver.register_session_gc_callback(_release_session_auto_complete)


class SqlEditorModule(PgAdminModule):
    """
    class SqlEditorModule(PgAdminModule)

        A module class for SQL Grid derived from PgAdminModule.
    """

    LABEL = gettext("Query Tool")

    def get_own_menuitems(self):
        return {'tools': [
            MenuItem(name='mnu_query_tool',
                     label=gettext('Query tool'),
                     priority=100,
                     callback='show_query_tool',
                     icon='fa fa-question',
                     url=url_for('help.static', filename='index.html'))
        ]}

    def get_exposed_url_endpoints(self):
        """
        Returns:
            list: URL endpoints for sqleditor module
        """
        return [
            'sqleditor.initialize_viewdata',
            'sqleditor.initialize_sqleditor',
            'sqleditor.initialize_sqleditor_with_did',
            'sqleditor.filter_validate',
            'sqleditor.panel',
            'sqleditor.close',
            'sqleditor.update_sqleditor_connection',

            'sqleditor.view_data_start',
            'sqleditor.query_tool_start',
            'sqleditor.poll',
            'sqleditor.fetch_window',
            'sqleditor.result_set',
            'sqleditor.fetch_all_from_start',
            'sqleditor.save',
            'sqleditor.inclusive_filter',
            'sqleditor.exclusive_filter',
            'sqleditor.remove_filter',
            'sqleditor.set_limit',
            'sqleditor.cancel_transaction',
            'sqleditor.get_object_name',
            'sqleditor.auto_commit',
            'sqleditor.auto_rollback',
            'sqleditor.autocomplete',
            'sqleditor.query_tool_download',
            'sqleditor.connection_status',
            'sqleditor.get_filter_data',
            'sqleditor.set_filter_data',
            'sqleditor.get_query_history',
            'sqleditor.add_query_history',
            'sqleditor.clear_query_history',
            'sqleditor.get_macro',
            'sqleditor.get_macros',
            'sqleditor.get_user_macros',
            'sqleditor.set_macros',
            'sqleditor.get_new_connection_data',
            'sqleditor.get_new_connection_servers',
            'sqleditor.get_new_connection_database',
            'sqleditor.get_new_connection_user',
            'sqleditor._check_server_connection_status',
            'sqleditor.get_new_connection_role',
            'sqleditor.connect_server',
            'sqleditor.server_cursor',
            'sqleditor.nlq_chat_stream',
            'sqleditor.explain_analyze_stream',
            'sqleditor.download_binary_data',
        ]

    def on_logout(self):
        """
        This is a callback function when user logout from pgAdmin
        :param user:
        :return:
        """
        with sqleditor_close_session_lock:
            if 'gridData' in session:
                for trans_id in session['gridData']:
                    close_sqleditor_session(trans_id)

                # Delete all grid data from session variable
                del session['gridData']

    def register_preferences(self):
        register_query_tool_preferences(self)


blueprint = SqlEditorModule(MODULE_NAME, __name__, static_url_path='/static')


@blueprint.route('/')
@pga_login_required
def index():
    return bad_request(
        errormsg=gettext('This URL cannot be requested directly.')
    )


@blueprint.route(
    '/initialize/viewdata/<int:trans_id>/<int:cmd_type>/<obj_type>/'
    '<int:sgid>/<int:sid>/<int:did>/<int:obj_id>',
    methods=["PUT", "POST"],
    endpoint="initialize_viewdata"
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def initialize_viewdata(trans_id, cmd_type, obj_type, sgid, sid, did, obj_id):
    """
    This method is responsible for creating an asynchronous connection.
    After creating the connection it will instantiate and initialize
    the object as per the object type. It will also create a unique
    transaction id and store the information into session variable.

    Args:
        cmd_type: Contains value for which menu item is clicked.
        obj_type: Contains type of selected object for which data grid to
        be render
        sgid: Server group Id
        sid: Server Id
        did: Database Id
        obj_id: Id of currently selected object
    """

    if request.data:
        _data = json.loads(request.data)
    else:
        _data = request.args or request.form

    filter_sql = _data['sql_filter'] if 'sql_filter' in _data else None
    server_cursor = _data['server_cursor'] if\
        'server_cursor' in _data and (
            _data['server_cursor'] == 'true' or _data['server_cursor'] is True
    ) else False
    dbname = _data['dbname'] if 'dbname' in _data else None

    kwargs = {
        'user': _data['user'] if 'user' in _data else None,
        'role': _data['role'] if 'role' in _data else None,
        'password': _data['password'] if 'password' in _data else None
    }

    server = get_server(sid)
    if server is None:
        return make_json_response(
            status=410, success=0,
            errormsg=gettext("Could not find the required server.")
        )
    if server.shared and server.user_id != current_user.id:
        # A non-owner connects with their own method and password, as in
        # _init_sqleditor(). Import here to avoid circular dependency.
        from pgadmin.browser.server_groups.servers import ServerModule
        shared_server = ServerModule.get_shared_server(server, sgid)
        if shared_server is not None:
            server = ServerModule.get_shared_server_properties(
                server, shared_server)
    if kwargs.get('password', None) is None:
        kwargs['encpass'] = server.password
    else:
        kwargs['encpass'] = None

    # Create the asynchronous connection with an id that cannot collide
    # with a numeric id already held by the connection manager.
    conn_id = new_conn_id(_CONN_ID_PREFIX)
    try:
        manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(sid)
        # default_conn is same connection which is created when user connect to
        # database from tree
        conn = manager.connection(conn_id=conn_id,
                                  auto_reconnect=False,
                                  use_binary_placeholder=True,
                                  array_to_string=True,
                                  **({"database": dbname} if dbname is not None
                                     else {"did": did}
                                     ))
        status, msg, is_ask_password, user, _, _ = _connect(
            conn,**kwargs)
        if not status:
            current_app.logger.error(msg)
            if conn.sign_in_again is True:
                return sign_in_again_response(server, msg)
            # A token method has no database password to ask for.
            if is_ask_password and not is_token_auth_method(
                    server.auth_method):
                return make_json_response(
                    success=0,
                    status=428,
                    result={
                        "server_label": server.name,
                        "username": user or server.username,
                        "errmsg": msg,
                        "prompt_password": True,
                        "save_password": bool(
                            _get_save_password_target(
                                server).save_password),
                        "allow_save_password": True
                        if ALLOW_SAVE_PASSWORD and
                        session.get('allow_save_password', None)
                        else False,
                    }
                )
            else:
                return internal_server_error(
                    errormsg=str(msg))
        default_conn = manager.connection(did=did)
    except (ConnectionLost, SSHTunnelConnectionLost):
        raise
    except Exception as e:
        current_app.logger.error(e)
        return internal_server_error(errormsg=str(e))

    status, msg = default_conn.connect()
    if not status:
        current_app.logger.error(msg)
        if default_conn.sign_in_again is True:
            return sign_in_again_response(server, msg)
        return internal_server_error(errormsg=str(msg))

    status, msg = conn.connect()
    if not status:
        current_app.logger.error(msg)
        if conn.sign_in_again is True:
            return sign_in_again_response(server, msg)
        return internal_server_error(errormsg=str(msg))
    try:
        # if object type is partition then it is nothing but a table.
        if obj_type == 'partition':
            obj_type = 'table'

        # Get the object as per the object type
        command_obj = ObjectRegistry.get_object(
            obj_type, conn_id=conn_id, sgid=sgid, sid=sid,
            did=did, obj_id=obj_id, cmd_type=cmd_type,
            sql_filter=filter_sql, server_cursor=server_cursor
        )

    except ObjectGone:
        raise
    except Exception as e:
        current_app.logger.error(e)
        return internal_server_error(errormsg=str(e))

    if 'gridData' not in session:
        sql_grid_data = dict()
    else:
        sql_grid_data = session['gridData']

    # if server disconnected and server password not saved, once re-connected
    # it will check for the old transaction object and restore the filter_sql
    # and data_sorting keys of the filter dialog into the
    # newly created command object.
    if str(trans_id) in sql_grid_data:
        old_trans_obj = pickle.loads(
            sql_grid_data[str(trans_id)]['command_obj'])
        # Only restore the filter/sorting when the previously stored object is
        # a filter-capable (View/Edit Data) command. The same trans_id may
        # have been used by a non-filter command such as the Query Tool, or by
        # an incompatible object persisted by an older version - neither
        # carries the _row_filter/_data_sorting attributes, and blindly
        # accessing them raises an AttributeError that prevents the tool (and,
        # in desktop mode, the application) from loading.
        if isinstance(old_trans_obj, SQLFilter) and \
                old_trans_obj.did == did and old_trans_obj.obj_id == obj_id:
            command_obj.set_filter(old_trans_obj._row_filter)
            command_obj.set_data_sorting(
                dict(data_sorting=old_trans_obj._data_sorting), True)

    # Set the value of database name, that will be used later
    command_obj.dbname = conn.db if conn.db else None

    # Use pickle to store the command object which will be used later by the
    # sql grid module.
    sql_grid_data[str(trans_id)] = {
        # -1 specify the highest protocol version available
        'command_obj': pickle.dumps(command_obj, -1)
    }

    # Store the grid dictionary into the session variable
    session['gridData'] = sql_grid_data

    return make_json_response(
        data={
            'conn_id': conn_id
        }
    )


@blueprint.route(
    '/panel/<int:trans_id>',
    methods=["POST"],
    endpoint='panel'
)
@pga_login_required
def panel(trans_id):
    """
    This method calls index.html to render the data grid.

    Args:
        trans_id: unique transaction id
    """

    from pgadmin.llm.utils import is_llm_enabled

    params = None
    if request.args:
        params = {k: v for k, v in request.args.items()}

    if request.form:
        for key, val in request.form.items():
            params[key] = val

    params['trans_id'] = trans_id

    # We need client OS information to render correct Keyboard shortcuts
    params['client_platform'] = UserAgent(request.headers.get('User-Agent'))\
        .platform

    params['is_linux'] = False
    from sys import platform as _platform
    if "linux" in _platform:
        params['is_linux'] = True

    # Fetch the server details
    params['bgcolor'] = None
    params['fgcolor'] = None

    s = get_server(int(params['sid']))
    if s:
        if s.shared and s.user_id != current_user.id:
            # Import here to avoid circular dependency
            from pgadmin.browser.server_groups.servers import ServerModule
            shared_server = ServerModule.get_shared_server(s, params['sgid'])
            s = ServerModule.get_shared_server_properties(s, shared_server)

        if s and s.bgcolor:
            # If background is set to white means we do not have to change
            # the title background else change it as per user specified
            # background
            if s.bgcolor != '#ffffff':
                params['bgcolor'] = s.bgcolor
            params['fgcolor'] = s.fgcolor or 'black'

        params['server_name'] = underscore_escape(s.name)
        if 'user' not in params:
            params['user'] = underscore_escape(s.username)
        if 'role' not in params and s.role:
            params['role'] = underscore_escape(s.role)
        params['llm_enabled'] = is_llm_enabled()
        params['layout'] = get_setting('SQLEditor/Layout')
        params['macros'] = get_user_macros()
        params['is_desktop_mode'] = current_app.PGADMIN_RUNTIME
        params['title'] = underscore_escape(params['title'])
        params['selectedNodeInfo'] = (
            underscore_escape(params['selectedNodeInfo']))
        if 'database_name' in params:
            params['database_name'] = (
                underscore_escape(params['database_name']))
        params['server_cursor'] = params[
            'server_cursor'] if 'server_cursor' in params else False

        return render_template(
            "sqleditor/index.html",
            title=underscore_escape(params['title']),
            params=json.dumps(params),
        )
    else:
        params['error'] = 'The server was not found.'
        return render_template(
            "sqleditor/index.html",
            title=None,
            params=json.dumps(params))


# Execute options that can be changed from the Query Tool toolbar, and which
# are kept on the transaction object.
EXECUTE_OPTIONS = ('auto_commit', 'auto_rollback', 'server_cursor')


@blueprint.route(
    '/initialize/sqleditor/<int:trans_id>/<int:sgid>/<int:sid>/'
    '<did>',
    methods=["POST"], endpoint='initialize_sqleditor_with_did'
)
@blueprint.route(
    '/initialize/sqleditor/<int:trans_id>/<int:sgid>/<int:sid>/'
    '<int:did>',
    methods=["POST"], endpoint='initialize_sqleditor_with_did'
)
@blueprint.route(
    '/initialize/sqleditor/<int:trans_id>/<int:sgid>/<int:sid>',
    methods=["POST"], endpoint='initialize_sqleditor'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def initialize_sqleditor(trans_id, sgid, sid, did=None):
    """
    This method is responsible for instantiating and initializing
    the query tool object. It will also create a unique
    transaction id and store the information into session variable.

    Args:
        sgid: Server group Id
        sid: Server Id
        did: Database Id
    """
    connect = True
    # Read the data if present. Skipping read may cause connection
    # reset error if data is sent from the client
    data = {}
    if request.data:
        data = json.loads(request.data)

    req_args = request.args
    if ('recreate' in req_args and
            req_args['recreate'] == '1'):
        connect = False

    kwargs = {
        'user': data['user'] if 'user' in data else None,
        'role': data['role'] if 'role' in data else None,
        'password': data['password'] if 'password' in data else None
    }
    # The execute options currently chosen on the toolbar, sent when the
    # transaction is re-created, so they are kept rather than reset to the
    # preferences. Anything other than a boolean falls back to the
    # preference in _init_sqleditor.
    for option in EXECUTE_OPTIONS:
        if isinstance(data.get(option), bool):
            kwargs[option] = data[option]

    is_error, errmsg, conn_id, version = _init_sqleditor(
        trans_id, connect, sgid, sid, did, data['dbname'], **kwargs)
    if is_error:
        return errmsg

    return make_json_response(
        data={
            'connId': str(conn_id),
            'serverVersion': version,
        }
    )


def _connect(conn, **kwargs):
    """
    Connect the database.
    :param conn: Connection instance.
    :param kwargs: user, role and password data from user.
    :return:
    """
    user = None
    role = None
    password = None
    is_ask_password = False
    if 'user' in kwargs and 'role' in kwargs:
        user = kwargs['user']
        role = kwargs['role'] if kwargs['role'] else None
        password = kwargs['password'] if kwargs['password'] else None
        encpass = kwargs['encpass'] if kwargs['encpass'] else None
        is_ask_password = True
    if user:
        status, msg = conn.connect(user=user, role=role,
                                   password=password, encpass=encpass)
    else:
        status, msg = conn.connect(**kwargs)

    return status, msg, is_ask_password, user, role, password


def _has_custom_credentials(manager, **kwargs):
    """
    Check whether the connection is being made with credentials that differ
    from the server's own user, role and stored password.
    :param manager: Server connection manager.
    :param kwargs: user, role and password data from user.
    :return: True if custom credentials were supplied.
    """
    user = kwargs.get('user')
    role = kwargs.get('role')
    return bool(kwargs.get('password') or
                (user and user != manager.user) or
                (role and role != manager.role))


def _get_row_limit(entry):
    """
    Return the row limit of a Query Tool tab, or -1 if there is none.

    :param entry: What the session stores for the tab
    """
    try:
        return pickle.loads(entry['command_obj']).get_limit()
    except Exception as e:
        # An older version may have stored something that cannot be read.
        current_app.logger.exception(e)
        return -1


def _release_old_connections(manager, entry, new_conn_ids):
    """
    Release the connections a Query Tool tab had before it was initialised
    again, with the results they hold.

    :param manager: Server manager of the tab's new connections
    :param entry: What the session stored for the tab until now
    :param new_conn_ids: Ids of the new connections, which are kept
    :return: Ids of the connections still in use, to be released later
    """
    in_use = []
    try:
        cmd_obj = pickle.loads(entry['command_obj'])
        if cmd_obj.sid != manager.sid:
            return in_use

        for conn_id in (cmd_obj.conn_id, getattr(cmd_obj, 'conn_id_ac', None),
                        *entry.get('old_conn_ids', ())):
            # Leave connections alone that the Query Tool did not open.
            if conn_id in new_conn_ids or not str(conn_id).startswith(
                    (_CONN_ID_PREFIX, _CONN_ID_AC_PREFIX)):
                continue
            conn = manager.connection_by_id(conn_id)
            if conn is None:
                continue
            # 0 is idle: no query is running and no transaction is open.
            if conn.connected() and (conn.has_active_download() or
                                     conn.transaction_status() != 0):
                in_use.append(conn_id)
            else:
                manager.release(conn_id=conn_id)
    except Exception as e:
        # The tab works without this, for example if an older version
        # stored something that cannot be read any more.
        current_app.logger.exception(e)
    return in_use


def _init_sqleditor(trans_id, connect, sgid, sid, did, dbname=None, **kwargs):
    # Reuse a connection id the caller already opened, so this session
    # keeps that connection. Otherwise mint one that cannot collide with
    # a numeric id.
    if 'conn_id' in kwargs:
        conn_id = kwargs.pop('conn_id')
    else:
        conn_id = new_conn_id(_CONN_ID_PREFIX)

    row_limit = kwargs.pop('row_limit', -1)
    conn_id_ac = new_conn_id(_CONN_ID_AC_PREFIX)
    server = get_server(sid)
    if server is None:
        return True, internal_server_error(
            errormsg=gettext(
                "Could not find the required server.")
        ), '', ''
    if server.shared and server.user_id != current_user.id:
        # Import here to avoid circular dependency
        from pgadmin.browser.server_groups.servers import ServerModule
        shared_server = ServerModule.get_shared_server(server, sgid)
        if shared_server is not None:
            server = ServerModule.get_shared_server_properties(server,
                                                               shared_server)
    manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(sid)

    if kwargs.get('password', None) is None:
        kwargs['encpass'] = server.password
    else:
        kwargs['encpass'] = None

    if did is None:
        did = manager.did
    try:
        command_obj = ObjectRegistry.get_object(
            'query_tool', conn_id=conn_id, sgid=sgid, sid=sid, did=did,
            conn_id_ac=conn_id_ac, **kwargs
        )
    except Exception as e:
        current_app.logger.error(e)
        return True, internal_server_error(errormsg=str(e)), '', ''

    pref = Preferences.module('sqleditor')

    if kwargs.get('auto_commit', None) is None:
        kwargs['auto_commit'] = pref.preference('auto_commit').get()
    if kwargs.get('auto_rollback', None) is None:
        kwargs['auto_rollback'] = pref.preference('auto_rollback').get()
    if kwargs.get('server_cursor', None) is None:
        kwargs['server_cursor'] = pref.preference('server_cursor').get()

    try:
        conn = manager.connection(conn_id=conn_id,
                                  auto_reconnect=False,
                                  use_binary_placeholder=True,
                                  array_to_string=True,
                                  **({"database": dbname} if dbname is not None
                                     else {"did": did}))

        if connect:
            status, msg, is_ask_password, user, _, _ = _connect(
                conn, **kwargs)
            if not status:
                current_app.logger.error(msg)
                if conn.sign_in_again is True:
                    return True, sign_in_again_response(server, msg), '', ''
                # A token method has no database password to ask for.
                if is_ask_password and not is_token_auth_method(
                        server.auth_method):
                    return True, make_json_response(
                        success=0,
                        status=428,
                        result={
                            "server_label": server.name,
                            "username": user or server.username,
                            "errmsg": msg,
                            "prompt_password": True,
                            "save_password": bool(
                                _get_save_password_target(
                                    server).save_password),
                            "allow_save_password": True
                            if ALLOW_SAVE_PASSWORD and
                            session.get('allow_save_password', None)
                            else False,
                        }
                    ), '', ''
                else:
                    return True, internal_server_error(
                        errormsg=str(msg)), '', ''

            # The autocomplete connection is normally opened lazily on the
            # first request, but that can only use the server's own user,
            # role and stored password. If the user supplied different
            # credentials, open it now whilst they are still available,
            # otherwise autocomplete would run as the wrong user, or fail.
            if pref.preference('autocomplete_on_key_press').get() or \
                    _has_custom_credentials(manager, **kwargs):
                conn_ac = manager.connection(conn_id=conn_id_ac,
                                             auto_reconnect=False,
                                             use_binary_placeholder=True,
                                             array_to_string=True,
                                             **({"database": dbname}
                                                if dbname is not None
                                                else {"did": did}))
                status, msg, is_ask_password, user, _, _ = _connect(
                    conn_ac, **kwargs)
                # Each physical connection gets its own token, so this one
                # can need a new sign-in although the first did not.
                if not status and conn_ac.sign_in_again is True:
                    current_app.logger.error(msg)
                    # No session is stored for close_sqleditor_session()
                    # to release these connections, so release them here.
                    # By id alone: a did would drop the database's info,
                    # which other connections use, and would release
                    # nothing for a database opened by name.
                    manager.release(conn_id=conn_id)
                    manager.release(conn_id=conn_id_ac)
                    return True, sign_in_again_response(server, msg), '', ''

    except (ConnectionLost, SSHTunnelConnectionLost) as e:
        current_app.logger.error(e)
        raise
    except Exception as e:
        current_app.logger.error(e)
        return True, internal_server_error(errormsg=str(e)), '', ''

    if 'gridData' not in session:
        sql_grid_data = dict()
    else:
        sql_grid_data = session['gridData']

    # Set the value of auto commit and auto rollback specified in Preferences
    command_obj.set_auto_commit(kwargs['auto_commit'])
    command_obj.set_auto_rollback(kwargs['auto_rollback'])
    command_obj.set_server_cursor(kwargs['server_cursor'])
    # Keep the row limit if the tab is initialised again, as the toolbar
    # still shows it.
    if str(trans_id) in sql_grid_data:
        row_limit = _get_row_limit(sql_grid_data[str(trans_id)])
    command_obj.set_limit(row_limit)

    # Set the value of database name, that will be used later
    command_obj.dbname = dbname if dbname else None
    # Remember the login (never the password) chosen for this connection, so
    # a lost autocomplete connection is reopened as the same user and role
    # rather than the server's defaults.
    command_obj.conn_user = kwargs.get('user')
    command_obj.conn_role = kwargs.get('role')
    # Use pickle to store the command object which will be used
    # later by the sql grid module.
    entry = {
        # -1 specify the highest protocol version available
        'command_obj': pickle.dumps(command_obj, -1)
    }
    if str(trans_id) in sql_grid_data:
        # The tab is initialised again, and has new connections now.
        entry['old_conn_ids'] = _release_old_connections(
            manager, sql_grid_data[str(trans_id)], (conn_id, conn_id_ac))
        auto_complete_objects.pop(_auto_complete_key(trans_id), None)
    sql_grid_data[str(trans_id)] = entry

    # Store the grid dictionary into the session variable
    session['gridData'] = sql_grid_data

    return False, '', conn_id, manager.version


@blueprint.route(
    '/initialize/sqleditor/update_connection/<int:trans_id>/'
    '<int:sgid>/<int:sid>/<int:did>',
    methods=["POST"], endpoint='update_sqleditor_connection'
)
@pga_login_required
def update_sqleditor_connection(trans_id, sgid, sid, did):
    # Remove transaction Id.
    with sqleditor_close_session_lock:
        data = json.loads(request.data)

        if 'gridData' not in session:
            return make_json_response(data={'status': True})

        grid_data = session['gridData']

        # Return from the function if transaction id not found
        if str(trans_id) not in grid_data:
            return make_json_response(data={'status': True})

        connect = True

        req_args = request.args
        if ('recreate' in req_args and
                req_args['recreate'] == '1'):
            connect = False

        # Old transaction
        _, _, _, trans_obj, session_obj = \
            check_transaction_status(trans_id)

        new_trans_id = str(secrets.choice(range(1, 9999999)))
        kwargs = {
            'user': data['user'],
            'role': data['role'] if 'role' in data else None,
            'password': data['password'] if 'password' in data else None,
        }
        # Keep the execute options from the old transaction, but only
        # booleans, as initialize_sqleditor() does; anything else falls
        # back to the preferences.
        for option in EXECUTE_OPTIONS:
            value = getattr(trans_obj, option, None)
            kwargs[option] = value if isinstance(value, bool) else None
        if session_obj is not None:
            kwargs['row_limit'] = _get_row_limit(session_obj)

        is_error, errmsg, conn_id, version = _init_sqleditor(
            new_trans_id, connect, sgid, sid, did, data['database_name'],
            **kwargs)

        if is_error:
            return errmsg
        else:
            try:
                _, _, _, _, new_session_obj = \
                    check_transaction_status(new_trans_id)

                new_session_obj['primary_keys'] = session_obj[
                    'primary_keys'] if 'primary_keys' in session_obj else None
                new_session_obj['columns_info'] = session_obj[
                    'columns_info'] if 'columns_info' in session_obj else None
                new_session_obj['client_primary_key'] = session_obj[
                    'client_primary_key'] if 'client_primary_key'\
                                             in session_obj else None

                close_sqleditor_session(trans_id)
                # Remove the information of unique transaction id from the
                # session variable.
                grid_data.pop(str(trans_id), None)
                session['gridData'] = grid_data
            except Exception as e:
                current_app.logger.error(e)

    return make_json_response(
        data={
            'connId': str(conn_id),
            'serverVersion': version,
            'trans_id': new_trans_id
        }
    )


@blueprint.route('/close/<int:trans_id>', methods=["DELETE"], endpoint='close')
@pga_login_required
def close(trans_id):
    """
    This method is used to close the asynchronous connection
    and remove the information of unique transaction id from
    the session variable.

    Args:
        trans_id: unique transaction id
    """
    with sqleditor_close_session_lock:
        # delete this session's SQLAutoComplete object
        auto_complete_objects.pop(_auto_complete_key(trans_id), None)

        if 'gridData' not in session:
            return make_json_response(data={'status': True})

        grid_data = session['gridData']
        # Return from the function if transaction id not found
        if str(trans_id) not in grid_data:
            return make_json_response(data={'status': True})

        try:
            close_sqleditor_session(trans_id)
            # Remove the information of unique transaction id from the
            # session variable.
            grid_data.pop(str(trans_id), None)
            session['gridData'] = grid_data

        except Exception as e:
            current_app.logger.error(e)
            return internal_server_error(errormsg=str(e))

    return make_json_response(data={'status': True})


@blueprint.route(
    '/filter/validate/<int:sid>/<int:did>/<int:obj_id>',
    methods=["PUT", "POST"], endpoint='filter_validate'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def validate_filter(sid, did, obj_id):
    """
    This method is used to validate the sql filter.

    Args:
        sid: Server Id
        did: Database Id
        obj_id: Id of currently selected object
    """
    if request.data:
        filter_data = json.loads(request.data)
    else:
        filter_data = request.args or request.form

    try:
        # Create object of SQLFilter class
        sql_filter_obj = SQLFilter(sid=sid, did=did, obj_id=obj_id)

        # Call validate_filter method to validate the SQL.
        status, res = sql_filter_obj.validate_filter(filter_data['filter_sql'])
        if not status:
            return internal_server_error(errormsg=str(res))
    except ObjectGone:
        raise
    except Exception as e:
        current_app.logger.error(e)
        return internal_server_error(errormsg=str(e))

    return make_json_response(data={'status': status, 'result': res})


def close_sqleditor_session(trans_id):
    """
    This function is used to cancel the transaction and release the connection.

    :param trans_id: Transaction id
    :return:
    """
    # Drop this session's autocomplete object, which holds the autocomplete
    # connection about to be released.
    auto_complete_objects.pop(_auto_complete_key(trans_id), None)

    if 'gridData' not in session or str(trans_id) not in session['gridData']:
        return

    cmd_obj_str = session['gridData'][str(trans_id)]['command_obj']
    # Use pickle.loads function to get the command object
    cmd_obj = pickle.loads(cmd_obj_str)

    manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(cmd_obj.sid)
    if manager is None:
        return

    # if connection id is None then no need to release the connection
    release_conn_by_id(manager, cmd_obj.conn_id, cmd_obj.did)
    # A command stored by an older version, or a View/Edit Data command,
    # has no autocomplete connection id.
    if hasattr(cmd_obj, 'conn_id_ac'):
        release_conn_by_id(manager, cmd_obj.conn_id_ac, cmd_obj.did)
    # Connections from before the tab was initialised again, which were still
    # in use then.
    for conn_id in session['gridData'][str(trans_id)].get('old_conn_ids', ()):
        release_conn_by_id(manager, conn_id, cmd_obj.did)

    # Check if all the connections of the adhoc server are closed, then
    # delete the server. Done after both releases, so a disconnected
    # entry that was just removed is not still counted as open.
    check_and_delete_adhoc_server(cmd_obj.sid)


def check_transaction_status(trans_id, auto_comp=False):
    """
    This function is used to check the transaction id
    is available in the session object and connection
    status.

    Args:
        trans_id: Transaction Id
        auto_comp: Auto complete flag

    Returns: status and connection object

    """

    if 'gridData' not in session:
        return False, ERROR_MSG_TRANS_ID_NOT_FOUND, None, None, None

    grid_data = session['gridData']

    # Return from the function if transaction id not found
    if str(trans_id) not in grid_data:
        return False, ERROR_MSG_TRANS_ID_NOT_FOUND, None, None, None

    # Fetch the object for the specified transaction id.
    # Use pickle.loads function to get the command object
    session_obj = grid_data[str(trans_id)]
    trans_obj = pickle.loads(session_obj['command_obj'])

    if auto_comp:
        conn_id = trans_obj.conn_id_ac
        connect = True
    else:
        conn_id = trans_obj.conn_id
        connect = True if 'connect' in request.args and \
                          request.args['connect'] == '1' else False
    try:
        manager = get_driver(
            PG_DEFAULT_DRIVER).connection_manager(trans_obj.sid)
        conn = manager.connection(
            did=trans_obj.did,
            conn_id=conn_id,
            auto_reconnect=False,
            use_binary_placeholder=True,
            array_to_string=True,
            **({"database": trans_obj.dbname} if hasattr(
                trans_obj, 'dbname') else {})
        )
    except (ConnectionLost, SSHTunnelConnectionLost, CryptKeyMissing):
        raise
    except Exception as e:
        current_app.logger.error(e)
        return False, internal_server_error(errormsg=str(e)), None, None, None

    if connect and conn and not conn.connected():
        status, msg = connect_as_transaction_user(conn, trans_obj)

        if not status:
            current_app.logger.error(msg)
            # Autocomplete has no other reconnect, so report the failure
            # rather than carrying on with the dead connection. Other
            # callers that pass connect=1 (view_data_start and save) go
            # on to query_tool_connection_check(), which reconnects again
            # and can ask for a password (HTTP 428) that the failure here
            # would otherwise pre-empt, so leave the failure to it.
            if auto_comp:
                return False, internal_server_error(errormsg=msg), \
                    None, None, None

    return True, None, conn, trans_obj, session_obj


@blueprint.route(
    '/view_data/start/<int:trans_id>',
    methods=["GET"], endpoint='view_data_start'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def start_view_data(trans_id):
    """
    This method is used to execute query using asynchronous connection.

    Args:
        trans_id: unique transaction id
    """
    limit = -1

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if not status and error_msg and type(error_msg) is Response:
        return error_msg

    # Check if connect is passed in the request.
    connect = 'connect' in request.args and request.args['connect'] == '1'

    # get the default connection as current connection which is attached to
    # trans id holds the cursor which has query result so we cannot use that
    # connection to execute another query otherwise we'll lose query result.

    try:
        manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(
            trans_obj.sid)
        default_conn = manager.connection(did=trans_obj.did,
                                          ** ({"database": trans_obj.dbname}
                                              if hasattr(trans_obj, 'dbname')
                                              else {}))
    except (ConnectionLost, SSHTunnelConnectionLost) as e:
        raise
    except Exception as e:
        current_app.logger.error(e)
        return internal_server_error(errormsg=str(e))

    # Connect to the Server if not connected.
    if not conn.connected() or not default_conn.connected():
        if connect:
            # This will check if view/edit data tool connection is lost or not,
            # if lost then it will reconnect
            status, error_msg, conn, trans_obj, session_obj, response = \
                query_tool_connection_check(trans_id)
            # This is required for asking user to enter password
            # when password is not saved for the server
            if response is not None:
                return response

        status, _ = default_conn.connect()
        if not status:
            return service_unavailable(
                gettext("Connection to the server has been lost."),
                info="CONNECTION_LOST"
            )

    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:

        # set fetched row count to 0 as we are executing query again.
        trans_obj.update_fetched_row_cnt(0)

        # Fetch the sql and primary_keys from the object
        sql = trans_obj.get_sql(default_conn)
        _, primary_keys = trans_obj.get_primary_keys(default_conn)

        session_obj['command_obj'] = pickle.dumps(trans_obj, -1)

        has_oids = False
        if trans_obj.object_type == 'table':
            # Fetch OIDs status
            has_oids = trans_obj.has_oids(default_conn)

        # Fetch the applied filter.
        filter_applied = trans_obj.is_filter_applied()

        # Fetch the limit for the SQL query
        limit = trans_obj.get_limit()

        can_edit = trans_obj.can_edit()
        can_filter = trans_obj.can_filter()
        can_insert = can_edit and trans_obj.can_insert()

        # Store the primary keys to the session object
        session_obj['primary_keys'] = primary_keys

        # Store the OIDs status into session object
        session_obj['has_oids'] = has_oids

        update_session_grid_transaction(trans_id, session_obj)

        conn.begin_execution()
        if trans_obj.server_cursor:
            conn.release_async_cursor()
            conn.execute_void("BEGIN;")

        # Execute sql asynchronously
        status, result = conn.execute_async(
            sql,
            server_cursor=trans_obj.server_cursor,
            bytea_as_hex=get_display_bytea_as_hex())

    else:
        status = False
        result = error_msg
        filter_applied = False
        can_edit = False
        can_filter = False
        can_insert = False
        sql = None

    return make_json_response(
        data={
            'status': status, 'result': result,
            'filter_applied': filter_applied,
            'limit': limit, 'can_edit': can_edit,
            'can_filter': can_filter, 'can_insert': can_insert,
            'sql': sql,
        }
    )


@blueprint.route(
    '/query_tool/start/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='query_tool_start'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def start_query_tool(trans_id):
    """
    This method is used to execute query using asynchronous connection.

    Args:
        trans_id: unique transaction id
    """

    sql = extract_sql_from_network_parameters(
        request.data, request.args, request.form
    )

    connect = 'connect' in request.args and request.args['connect'] == '1'

    is_error, errmsg = check_and_upgrade_to_qt(trans_id, connect)
    if is_error:
        return make_json_response(success=0, errormsg=errmsg,
                                  info=ERROR_MSG_FAIL_TO_PROMOTE_QT,
                                  status=404)

    return StartRunningQuery(blueprint, current_app.logger).execute(
        sql, trans_id, session, connect
    )


def extract_sql_from_network_parameters(request_data, request_arguments,
                                        request_form_data):
    if request_data:
        sql_parameters = json.loads(request_data)

        if isinstance(sql_parameters, str):
            return dict(sql=str(sql_parameters), explain_plan=None)
        return sql_parameters
    else:
        return request_arguments or request_form_data


@blueprint.route('/poll/<int:trans_id>', methods=["GET"], endpoint='poll')
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def poll(trans_id):
    """
    This method polls the result of the asynchronous query and returns
    the result.

    Args:
        trans_id: unique transaction id
    """
    result = None
    rows_affected = 0
    rows_fetched_from = 0
    rows_fetched_to = 0
    columns = dict()
    columns_info = None
    primary_keys = None
    types = {}
    client_primary_key = None
    has_oids = False
    oids = None
    additional_messages = None
    notifies = None
    data_obj = {}
    result_sets = {}
    rows_truncated = False
    explain_results = None
    editing = {}
    data_result_rows_per_page = Preferences.module(MODULE_NAME).\
        preference('data_result_rows_per_page').get()
    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if type(error_msg) is Response:
        return error_msg

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    is_thread_alive = False
    if trans_obj.get_thread_native_id():
        for thread in threading.enumerate():
            _native_id = thread.native_id if hasattr(thread, 'native_id'
                                                     ) else thread.ident
            if _native_id == trans_obj.get_thread_native_id() and\
                    thread.is_alive():
                is_thread_alive = True
                break

    # if transaction object is instance of QueryToolCommand
    # and transaction aborted for some reason then issue a
    # rollback to cleanup
    if isinstance(trans_obj, QueryToolCommand):
        trans_status = conn.transaction_status()
        if trans_status == TX_STATUS_INERROR and trans_obj.auto_rollback:
            conn.execute_void("ROLLBACK;")

    if is_thread_alive:
        status = 'Busy'
        messages = conn.messages()
        if messages and len(messages) > 0:
            result = ''.join(messages)
    elif status and conn is not None and session_obj is not None:
        status, result = conn.poll(
            formatted_exception_msg=True, no_result=True)
        if not status:
            if not conn.connected():
                return service_unavailable(
                    gettext("Connection to the server has been lost."),
                    info="CONNECTION_LOST",
                )

            messages = conn.messages()
            if messages and len(messages) > 0:
                additional_messages = ''.join(messages)
                result = '{0}\n{1}\n\n{2}'.format(
                    additional_messages,
                    gettext('******* Error *******'),
                    result
                )

            transaction_status = conn.transaction_status() if conn else 0
            query_len_data = {
                'transaction_status': transaction_status,
                'explain_query_length':
                get_explain_query_length(conn._Connection__async_cursor._query)
                if conn._Connection__async_cursor and
                conn._Connection__async_cursor._query else 0,
                **conn.get_explain_error()
            }
            # The poll request itself succeeded; it is the query that
            # failed. Return the error with HTTP 200 so that proxies which
            # replace the body of 5xx responses do not hide it from the
            # Query Tool.
            return make_json_response(
                success=0, errormsg=result, data=query_len_data
            )
        elif status == ASYNC_OK:
            status = 'Success'
            rows_affected = conn.rows_affected()

            st, result = \
                conn.async_fetchmany_2darray(data_result_rows_per_page + 1
                                             if trans_obj.server_cursor
                                             else data_result_rows_per_page
                                             )

            # There may be additional messages even if result is present
            # eg: Function can provide result as well as RAISE messages
            messages = conn.messages()
            if messages:
                additional_messages = ''.join(messages)
            notifies = conn.get_notifies()
            result_sets = conn.get_result_sets()
            rows_truncated = conn.rows_truncated
            explain_results = conn.get_explain_results()
            is_editable = not isinstance(trans_obj, QueryToolCommand) or \
                conn.is_result_editable()
            if not is_editable:
                _make_results_read_only(trans_id, trans_obj, session_obj)

            if st:
                if 'primary_keys' in session_obj:
                    primary_keys = session_obj['primary_keys']

                # Fetch column information
                columns_info = conn.get_column_info()
                client_primary_key = generate_client_primary_key_name(
                    columns_info
                )
                session_obj['client_primary_key'] = client_primary_key

                # If trans_obj is a QueryToolCommand then check for updatable
                # resultsets and primary keys
                if isinstance(trans_obj, QueryToolCommand) and \
                        is_editable and \
                        trans_obj.check_updatable_results_pkeys_oids():
                    _, primary_keys = trans_obj.get_primary_keys()
                    session_obj['has_oids'] = trans_obj.has_oids()
                    # Update command_obj in session obj
                    session_obj['command_obj'] = pickle.dumps(
                        trans_obj, -1)
                    # If primary_keys exist, add them to the session_obj to
                    # allow for saving any changes to the data
                    if primary_keys is not None:
                        session_obj['primary_keys'] = primary_keys

                # The result shown is one of several, or the only one.
                editable_command = None
                execution_id = conn.execution_id
                result_index = result_sets.get('active_result_index')
                if isinstance(trans_obj, QueryToolCommand):
                    if is_editable:
                        editable_command = copy.copy(trans_obj) \
                            if trans_obj.can_edit() else None
                    else:
                        editable_command = _get_editable_command(
                            conn, trans_obj, columns_info, execution_id,
                            result_index)
                        if editable_command:
                            _, primary_keys = \
                                editable_command.get_primary_keys()
                            has_oids = editable_command.has_oids()
                            oids = {'oid': 'oid'} if has_oids else None
                    editing = _get_editing_flags(editable_command)

                if 'has_oids' in session_obj:
                    has_oids = session_obj['has_oids']
                    if has_oids:
                        oids = {'oid': 'oid'}

                if columns_info is not None:
                    # Only QueryToolCommand or TableCommand can be editable
                    if editable_command:
                        columns = editable_command.get_columns_types(conn)
                    elif hasattr(trans_obj, 'obj_id') and \
                            trans_obj.can_edit():
                        columns = trans_obj.get_columns_types(conn)

                    else:
                        columns = _get_column_types(columns_info)

                if columns:
                    st, types = fetch_pg_types(columns, trans_obj)

                    if not st:
                        return internal_server_error(types)

                    _name_columns(columns, types)
                    session_obj['columns_info'] = columns

                if editable_command:
                    _keep_editable_result(
                        conn, editable_command, columns, columns_info,
                        client_primary_key, execution_id, result_index)

                # status of async_fetchmany_2darray is True and result is none
                # means nothing to fetch
                if result and rows_affected > -1:
                    res_len = len(result)

                    if res_len > 0:
                        rows_fetched_from = trans_obj.get_fetched_row_cnt()
                        trans_obj.update_fetched_row_cnt(
                            rows_fetched_from + res_len)
                        rows_fetched_from += 1
                        rows_fetched_to = trans_obj.get_fetched_row_cnt()
                        session_obj['command_obj'] = pickle.dumps(
                            trans_obj, -1)

                # As we changed the transaction object we need to
                # restore it and update the session variable.
                update_session_grid_transaction(trans_id, session_obj)

            # Procedure/Function output may comes in the form of Notices
            # from the database server, so we need to append those outputs
            # with the original result.
            if result is None:
                result = conn.status_message()
                if result is not None and additional_messages is not None:
                    result = additional_messages + result
                else:
                    result = result if result is not None \
                        else additional_messages

        elif status == ASYNC_EXECUTION_ABORTED:
            status = 'Cancel'
        else:
            status = 'Busy'
            messages = conn.messages()
            if messages and len(messages) > 0:
                result = ''.join(messages)

    else:
        status = 'NotConnected'
        result = error_msg

    transaction_status = conn.transaction_status() if conn else 0
    data_obj['db_name'] = conn.db if conn else None

    data_obj['db_id'] = trans_obj.did \
        if trans_obj is not None and hasattr(trans_obj, 'did') else 0

    page_size = rows_fetched_to - rows_fetched_from + 1

    # Check the next recordset/page is available or not for the server cursor
    next_page = 0
    if (trans_obj.server_cursor and result and len(result) > 0 and
            len(result) > data_result_rows_per_page):
        result = result[0:len(result) - 1]
        next_page = 1
        rows_fetched_to = rows_fetched_to - 1

    pagination = {
        'page_size': page_size,
        'page_count': math.ceil(conn.total_rows / page_size),
        'page_no': math.floor((rows_fetched_from - 1) / page_size) + 1,
        'rows_from': rows_fetched_from,
        'rows_to': rows_fetched_to,
        'next_page': next_page
    }

    return make_json_response(
        data={
            'status': status, 'result': result,
            'rows_affected': rows_affected,
            'rows_fetched_from': rows_fetched_from,
            'rows_fetched_to': rows_fetched_to,
            'additional_messages': additional_messages,
            'notifies': notifies,
            'colinfo': columns_info,
            'primary_keys': primary_keys,
            'types': types,
            'client_primary_key': client_primary_key,
            'has_oids': has_oids,
            'oids': oids,
            'transaction_status': transaction_status,
            'data_obj': data_obj,
            'pagination': pagination,
            'server_cursor': trans_obj.server_cursor,
            'rows_truncated': rows_truncated,
            'execution_id': conn.execution_id if conn else None,
            'active_result_index': result_sets.get('active_result_index'),
            'result_sets_truncated':
                result_sets.get('result_sets_truncated', False),
            'result_sets': result_sets.get('result_sets', []),
            'explain_results': explain_results,
            **editing
        }
    )


def _get_editing_flags(command):
    """Return what to tell the client about editing a result."""
    can_edit = command is not None and command.can_edit()
    return {
        'can_edit': can_edit,
        'can_insert': can_edit and command.can_insert()
    }


def _name_columns(columns, types):
    """Add the names needed to save changes to the columns of a result."""
    for col_name, col_info in columns.items():
        for col_type in types:
            if col_type['oid'] == col_info['type_code']:
                col_info['type_name'] = col_type['typname']

        # Using characters %, (, ) in the argument names is not
        # supported in psycopg
        col_info['pgadmin_alias'] = re.sub("[%()]+", "|", col_name).\
            encode('unicode_escape').decode('utf-8')


def _get_editable_command(conn, trans_obj, columns_info, execution_id, index):
    """
    Return a command object to edit one of the result sets of the last script
    with, or None if it is read-only.

    Args:
        conn: the connection of the Query Tool
        trans_obj: its command object, which is not changed
        columns_info: the columns of the result set. Changed to tell which of
        them are editable
        execution_id: id of the script
        index: index of the result set
    """
    conn.set_editable_result(execution_id, index, None)
    if not isinstance(trans_obj, QueryToolCommand) or \
            not conn.can_edit_result_set(
                execution_id, index, are_multi_result_sets_editable()) or \
            conn.transaction_status() == TX_STATUS_INERROR:
        return None
    try:
        command = trans_obj.for_result_set(columns_info)
    except ExecuteError as e:
        # It can still be shown.
        current_app.logger.warning(
            'Could not check if a result set can be edited: {0}'.format(e))
        return None
    return command if command.can_edit() else None


def _keep_editable_result(conn, command, columns, columns_info,
                          client_primary_key, execution_id, index):
    conn.set_editable_result(execution_id, index, EditableResultSet(
        command, columns, columns_info, client_primary_key,
        conn.is_only_result_set(execution_id, index),
        conn.get_saved_keys(execution_id, index)))


def _get_column_types(columns_info):
    """
    Return the type details of the columns of a result that isn't editable,
    by column name.
    """
    return {
        col['name']: {
            'type_code': col['type_code'],
            'type_name': None,
            'internal_size': col['internal_size'],
            'display_size': col['display_size']
        } for col in columns_info
    }


def _make_results_read_only(trans_id, trans_obj, session_obj):
    """
    Forget everything save() needs, so that it refuses to change data even
    if the results of an earlier query were editable.
    """
    trans_obj.is_updatable_resultset = False
    session_obj.pop('primary_keys', None)
    session_obj.pop('has_oids', None)
    session_obj['command_obj'] = pickle.dumps(trans_obj, -1)
    update_session_grid_transaction(trans_id, session_obj)


def _get_requested_result(conn, params):
    """
    Find the result set a request is for, when it names one with
    execution_id and result_index.

    Args:
        conn: the connection of the Query Tool
        params: the parameters of the request

    Returns:
        A cursor on the result set, or None if the request doesn't name one,
        and the response to send if it can't be used.
    """
    execution_id = params.get('execution_id')
    index = params.get('result_index')
    if execution_id is None and index is None:
        return None, None

    try:
        if not execution_id:
            raise ValueError
        index = int(index)
    except (TypeError, ValueError):
        return None, bad_request(errormsg=gettext(
            'Both execution_id and result_index are required to read a '
            'result set.'))

    # The Query Tool offers to reconnect in this case, whereas it clears the
    # grid if the result set is gone.
    if not conn.connected():
        return None, service_unavailable(
            gettext("Connection to the server has been lost."),
            info="CONNECTION_LOST")

    cur = conn.get_result_cursor(execution_id, index)
    if cur is None:
        return None, gone(
            errormsg=gettext('This result set is no longer available. Run '
                             'the query again to see it.'),
            info='RESULT_SET_GONE')
    return cur, None


@blueprint.route(
    '/result_set/<int:trans_id>/<execution_id>/<int:index>',
    methods=["GET"], endpoint='result_set'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def result_set(trans_id, execution_id, index):
    """
    Return the first page of one of the result sets of the last script, in
    the form poll() returns that of the last statement.

    Args:
        trans_id: unique transaction id
        execution_id: identifies the script, as returned when it was started
        index: index of the result set in the result_sets poll() returned
    """
    status, error_msg, conn, trans_obj, _ = check_transaction_status(trans_id)

    if isinstance(error_msg, Response):
        return error_msg
    if not status:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    cur, response = _get_requested_result(
        conn, {'execution_id': execution_id, 'result_index': index})
    if response is not None:
        return response

    rows_per_page = Preferences.module(MODULE_NAME).preference(
        'data_result_rows_per_page').get()
    total_rows = cur.get_rowcount()
    columns_info = conn.get_result_column_info(cur)
    rows = cur.fetchwindow(0, rows_per_page - 1, _tupples=True)

    client_primary_key = generate_client_primary_key_name(columns_info)
    # A script that has been started since has the results freed, so this
    # is about the same result set, or about none.
    command = _get_editable_command(
        conn, trans_obj, columns_info, execution_id, index)
    columns = command.get_columns_types() if command else \
        _get_column_types(columns_info)
    has_oids = command is not None and command.has_oids()

    # The names of the types are only for display, so do without them if they
    # can't be looked up, e.g. in a transaction that has failed.
    st, types = fetch_pg_types(columns, trans_obj)
    if not st:
        types = []
        command = None

    if command:
        _name_columns(columns, types)
        _keep_editable_result(
            conn, command, columns, columns_info, client_primary_key,
            execution_id, index)

    rows_from = 1 if rows else 0
    return make_json_response(
        data={
            'status': 'Success', 'result': rows,
            'rows_affected': total_rows,
            'rows_fetched_from': rows_from,
            'rows_fetched_to': len(rows),
            'additional_messages': None,
            'notifies': None,
            'colinfo': columns_info,
            'primary_keys': command.get_primary_keys()[1] if command else None,
            'types': types,
            'client_primary_key': client_primary_key,
            'has_oids': has_oids,
            'oids': {'oid': 'oid'} if has_oids else None,
            **_get_editing_flags(command),
            'transaction_status': conn.transaction_status(),
            'data_obj': {
                'db_name': conn.db,
                'db_id': getattr(trans_obj, 'did', 0)
            },
            'pagination': _get_result_pagination(
                total_rows, len(rows) or 1, rows_from, len(rows)),
            'server_cursor': False,
            'rows_truncated': cur.rows_truncated,
            'execution_id': execution_id,
            'result_index': index,
        }
    )


def _get_result_pagination(total_rows, page_size, rows_from, rows_to):
    return {
        'page_size': page_size,
        'page_count': math.ceil(total_rows / page_size),
        'page_no': math.floor((rows_from - 1) / page_size) + 1,
        'rows_from': rows_from,
        'rows_to': rows_to,
        'next_page': 0
    }


@blueprint.route(
    '/fetch_window/<int:trans_id>/<int:from_rownum>/<int:to_rownum>',
    methods=["GET"], endpoint='fetch_window'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def fetch_window(trans_id, from_rownum=0, to_rownum=0):
    result = None
    rows_fetched_from = 0
    rows_fetched_to = 0

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None:
        cur, response = _get_requested_result(conn, request.args)
        if response is not None:
            return response
        if cur is not None:
            result = cur.fetchwindow(from_rownum - 1, to_rownum - 1,
                                     _tupples=True)
            rows_from = from_rownum if result else 0
            return make_json_response(
                data={
                    'status': 'Success',
                    'result': result,
                    'pagination': _get_result_pagination(
                        cur.get_rowcount(),
                        max(to_rownum - from_rownum + 1, 1), rows_from,
                        rows_from + len(result) - 1 if result else 0),
                    'row_count': cur.get_rowcount(),
                }
            )

    if status and conn is not None and session_obj is not None:
        # rownums start from 0 but UI will ask from 1
        # to_rownum: Fetch 1 extra row to check whether next
        # recordset is available or not, this is required for server cursor.

        status, result = conn.async_fetchmany_2darray(
            records=None, from_rownum=from_rownum - 1, to_rownum=to_rownum if
            trans_obj.server_cursor else to_rownum - 1)
        if not status:
            status = 'Error'
        else:
            status = 'Success'
            res_len = len(result) if result else 0

            if res_len:
                rows_fetched_from = from_rownum
                rows_fetched_to = rows_fetched_from + res_len - 1
                session_obj['command_obj'] = pickle.dumps(trans_obj, -1)
                update_session_grid_transaction(trans_id, session_obj)
    else:
        status = 'NotConnected'
        result = error_msg

    page_size = to_rownum - from_rownum + 1

    # Check the next recordset/page is available or not for the server cursor
    next_page = 0
    if trans_obj.server_cursor and len(result) > 0 and len(result) > page_size:
        result = result[0:len(result) - 1]
        next_page = 1
        rows_fetched_to = rows_fetched_to - 1

    pagination = {
        'page_size': page_size,
        'page_count': math.ceil(conn.total_rows / page_size),
        'page_no': math.floor((rows_fetched_from - 1) / page_size) + 1,
        'rows_from': rows_fetched_from,
        'rows_to': rows_fetched_to,
        'next_page': next_page
    }
    return make_json_response(
        data={
            'status': status,
            'result': result,
            'pagination': pagination,
            'row_count': conn.row_count,
        }
    )


@blueprint.route(
    '/fetch_all_from_start/<int:trans_id>/<int:limit>', methods=["GET"],
    endpoint='fetch_all_from_start'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def fetch_all_from_start(trans_id, limit=-1):
    """
    This function is used to fetch all the records from start and reset
    the cursor back to it's previous position.
    """
    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None:
        cur, response = _get_requested_result(conn, request.args)
        if response is not None:
            return response
        if cur is not None:
            return make_json_response(
                data={
                    'status': 'Success',
                    'result': cur.fetchmany(limit, _tupples=True)
                }
            )

    if status and conn is not None and session_obj is not None:
        # Reset the cursor to start to fetch all the records.
        conn.reset_cursor_at(0)

        status, result = conn.async_fetchmany_2darray(limit)
        if not status:
            status = 'Error'
        else:
            status = 'Success'

        # Reset the cursor back to it's actual position
        conn.reset_cursor_at(trans_obj.get_fetched_row_cnt())
    else:
        status = 'NotConnected'
        result = error_msg

    return make_json_response(
        data={
            'status': status,
            'result': result
        }
    )


def fetch_pg_types(columns_info, trans_obj):
    """
    This method is used to fetch the pg types, which is required
    to map the data type comes as a result of the query.

    Args:
        columns_info:
    """

    # get the default connection as current connection attached to trans id
    # holds the cursor which has query result so we cannot use that connection
    # to execute another query otherwise we'll lose query result.

    manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(trans_obj.sid)
    default_conn = manager.connection(conn_id=trans_obj.conn_id,
                                      did=trans_obj.did)

    # Connect to the Server if not connected.
    res = []
    if not default_conn.connected():
        status, msg = default_conn.connect()
        if not status:
            return status, msg

    oids = [columns_info[col]['type_code'] for col in columns_info]

    if oids:
        status, res = default_conn.execute_dict(
            "SELECT oid, pg_catalog.format_type(oid, NULL) AS typname FROM "
            "pg_catalog.pg_type WHERE oid = ANY(%s) ORDER BY oid;", [oids]
        )

        if not status:
            return False, res

        return status, res['rows']
    else:
        return True, []


def generate_client_primary_key_name(columns_info):
    temp_key = '__temp_PK'
    if not columns_info:
        return temp_key

    initial_temp_key_len = len(temp_key)
    duplicate = False
    suffix = 1
    while True:
        for col in columns_info:
            if col['name'] == temp_key:
                duplicate = True
                break
        if duplicate:
            if initial_temp_key_len == len(temp_key):
                temp_key += str(suffix)
                suffix += 1
            else:
                temp_key = temp_key[:-1] + str(suffix)
                suffix += 1
            duplicate = False
        else:
            break
    return temp_key


def _check_and_connect(trans_obj):
    """
    Check and connect to the database for transaction.
    :param trans_obj: Transaction object.
    :return: If any error return error with error msg,
    if not then return connection object.
    """
    manager = get_driver(
        PG_DEFAULT_DRIVER).connection_manager(trans_obj.sid)
    if hasattr(trans_obj, 'conn_id'):
        conn = manager.connection(did=trans_obj.did,
                                  conn_id=trans_obj.conn_id)
    else:
        conn = manager.connection(did=trans_obj.did)  # default connection

    # Connect to the Server if not connected.
    if not conn.connected():
        status, msg = connect_as_transaction_user(conn, trans_obj)
        if not status:
            return True, msg, conn
    return False, '', conn


@blueprint.route(
    '/save/<int:trans_id>', methods=["PUT", "POST"], endpoint='save'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def save(trans_id):
    """
    This method is used to save the data changes to the server. They are to
    the result set given by execution_id and result_index, which are needed
    if the last script returned several.

    Args:
        trans_id: unique transaction id
    """
    if request.data:
        changed_data = json.loads(request.data)
    else:
        changed_data = request.args or request.form
    # Check if connect is passed in the request.
    connect = 'connect' in request.args and request.args['connect'] == '1'

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:

        if isinstance(trans_obj, QueryToolCommand) and (
                changed_data.get('execution_id') is not None or
                changed_data.get('result_index') is not None):
            return _save_result_set(trans_id, trans_obj, changed_data, connect)
        if isinstance(trans_obj, QueryToolCommand) and \
                conn.has_several_result_sets:
            return _get_save_response(conn, False, gettext(
                'The script returned several result sets, so execution_id '
                'and result_index are required to save changes.'))

        # If there is no primary key found then return from the function.
        if ('primary_keys' not in session_obj or
            len(session_obj['primary_keys']) <= 0 or
                len(changed_data) <= 0) and 'has_oids' not in session_obj:
            return make_json_response(
                data={
                    'status': False,
                    'result': gettext('No primary key found for this object, '
                                      'so unable to save records.')
                }
            )

        if connect:
            # This will check if view/edit data tool connection is lost or not,
            # if lost then it will reconnect
            status, error_msg, conn, trans_obj, session_obj, response = \
                query_tool_connection_check(trans_id)
            # This is required for asking user to enter password
            # when password is not saved for the server
            if response is not None:
                return response
            # The reconnect failed (e.g. the user the connection was
            # changed to cannot log in), so report it; there is no
            # transaction object to carry on with.
            if not status:
                return make_json_response(
                    data={'status': False, 'result': error_msg}
                )

        is_error, _, conn = _check_and_connect(trans_obj)
        if is_error:
            return service_unavailable(
                gettext("Connection to the server has been lost."),
                info="CONNECTION_LOST"
            )

        status, res, query_results, _rowid = trans_obj.save(
            changed_data,
            session_obj['columns_info'],
            session_obj['client_primary_key'],
            conn)
    else:
        status = False
        res = error_msg
        query_results = None
        _rowid = None

    return _get_save_response(conn, status, res, query_results, _rowid)


def _get_save_response(conn, status, res, query_results=None, _rowid=None):
    return make_json_response(
        data={
            'status': status,
            'result': res,
            'query_results': query_results,
            '_rowid': _rowid,
            'transaction_status': conn.transaction_status()
        }
    )


def _save_result_set(trans_id, trans_obj, changed_data, connect):
    """
    Save changes to one of the result sets of the last script, using only
    what is known about that one.

    Args:
        trans_id: unique transaction id
        trans_obj: the command object of the Query Tool
        changed_data: the changes, with execution_id and result_index
        connect: whether to connect again if the connection was lost
    """
    if connect:
        status, error_msg, _, _, _, response = \
            query_tool_connection_check(trans_id)
        if response is not None:
            return response
        if not status:
            return make_json_response(
                data={'status': False, 'result': error_msg})

    conn = get_driver(PG_DEFAULT_DRIVER).connection_manager(
        trans_obj.sid).connection(did=trans_obj.did,
                                  conn_id=trans_obj.conn_id)
    cur, response = _get_requested_result(conn, changed_data)
    if response is not None:
        return response

    execution_id = changed_data['execution_id']
    index = int(changed_data['result_index'])
    editable = conn.get_editable_result(execution_id, index)
    if editable is None or not conn.can_edit_result_set(
            execution_id, index, are_multi_result_sets_editable()):
        return _get_save_response(
            conn, False, gettext('This result set is read-only.'))

    try:
        is_table_unchanged = editable.command.is_table_unchanged(conn)
    except ExecuteError as e:
        return _get_save_response(conn, False, e.error_msg)
    if not is_table_unchanged:
        return _get_save_response(conn, False, gettext(
            'The table of this result set has been changed. Run the query '
            'again to edit it.'))

    # It may have been changed since the query was run.
    editable.command.set_auto_commit(trans_obj.auto_commit)
    return _get_save_response(conn, *editable.command.save(
        changed_data, editable.columns_info, editable.client_primary_key,
        conn, editable, cur))


@blueprint.route(
    '/filter/inclusive/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='inclusive_filter'
)
@pga_login_required
def append_filter_inclusive(trans_id):
    """
    This method is used to append and apply the filter.

    Args:
        trans_id: unique transaction id
    """
    if request.data:
        filter_data = json.loads(request.data)
    else:
        filter_data = request.args or request.form

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:

        res = None
        filter_sql = ''
        driver = get_driver(PG_DEFAULT_DRIVER)

        for column_name in filter_data:
            column_value = filter_data[column_name]
            if column_value is None:
                filter_sql = driver.qtIdent(conn, column_name) + ' IS NULL '
            else:
                filter_sql = driver.qtIdent(
                    conn, column_name
                ) + ' = ' + driver.qtLiteral(column_value, conn)

        trans_obj.append_filter(filter_sql)

        # As we changed the transaction object we need to
        # restore it and update the session variable.
        session_obj['command_obj'] = pickle.dumps(trans_obj, -1)
        update_session_grid_transaction(trans_id, session_obj)
    else:
        status = False
        res = error_msg

    return make_json_response(data={'status': status, 'result': res})


@blueprint.route(
    '/filter/exclusive/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='exclusive_filter'
)
@pga_login_required
def append_filter_exclusive(trans_id):
    """
    This method is used to append and apply the filter.

    Args:
        trans_id: unique transaction id
    """
    if request.data:
        filter_data = json.loads(request.data)
    else:
        filter_data = request.args or request.form

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)
    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:

        res = None
        filter_sql = ''
        driver = get_driver(PG_DEFAULT_DRIVER)

        for column_name in filter_data:
            column_value = filter_data[column_name]
            if column_value is None:
                filter_sql = driver.qtIdent(
                    conn, column_name) + ' IS NOT NULL '
            else:
                filter_sql = driver.qtIdent(
                    conn, column_name
                ) + ' IS DISTINCT FROM ' + driver.qtLiteral(column_value, conn)

        # Call the append_filter method of transaction object
        trans_obj.append_filter(filter_sql)

        # As we changed the transaction object we need to
        # restore it and update the session variable.
        session_obj['command_obj'] = pickle.dumps(trans_obj, -1)
        update_session_grid_transaction(trans_id, session_obj)
    else:
        status = False
        res = error_msg

    return make_json_response(data={'status': status, 'result': res})


@blueprint.route(
    '/filter/remove/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='remove_filter'
)
@pga_login_required
def remove_filter(trans_id):
    """
    This method is used to remove the filter.

    Args:
        trans_id: unique transaction id
    """

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:

        res = None

        # Call the remove_filter method of transaction object
        trans_obj.remove_filter()

        # As we changed the transaction object we need to
        # restore it and update the session variable.
        session_obj['command_obj'] = pickle.dumps(trans_obj, -1)
        update_session_grid_transaction(trans_id, session_obj)
    else:
        status = False
        res = error_msg

    return make_json_response(data={'status': status, 'result': res})


@blueprint.route(
    '/limit/<int:trans_id>', methods=["PUT", "POST"], endpoint='set_limit'
)
@pga_login_required
def set_limit(trans_id):
    """
    This method is used to set the limit for the SQL.

    Args:
        trans_id: unique transaction id
    """
    if request.data:
        limit = json.loads(request.data)
    else:
        limit = request.args or request.form

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:

        res = None

        # The limit of the Query Tool is given to the driver rather than
        # added to the SQL.
        if isinstance(trans_obj, QueryToolCommand) and (
                type(limit) is not int or
                not (limit == -1 or 0 < limit <= MAX_ROW_LIMIT)):
            return bad_request(errormsg=gettext(
                'The row limit must be a positive number, or -1 for no '
                'limit.'))

        # Call the set_limit method of transaction object
        trans_obj.set_limit(limit)

        # As we changed the transaction object we need to
        # restore it and update the session variable.
        session_obj['command_obj'] = pickle.dumps(trans_obj, -1)
        update_session_grid_transaction(trans_id, session_obj)
    else:
        status = False
        res = error_msg

    return make_json_response(data={'status': status, 'result': res})


def _check_for_transaction_before_cancel(trans_id):
    """
    Check if transaction exists or not before cancel it.
    :param trans_id: Transaction ID for check.
    :return: return error is transaction not found, else return grid data.
    """

    if 'gridData' not in session:
        return True, ''

    grid_data = session['gridData']

    # Return from the function if transaction id not found
    if str(trans_id) not in grid_data:
        return True, ''

    return False, grid_data


def _check_and_cancel_transaction(trans_obj, delete_connection, conn, manager):
    """
    Check for connection and cancel current transaction.
    :param trans_obj: transaction object for cancel.
    :param delete_connection: Flag for remove connection.
    :param conn: Connection
    :param manager: Manager
    :return: Return status and result of transaction cancel.
    """
    if conn.connected():
        # on successful connection cancel the running transaction
        status, result = conn.cancel_transaction(
            trans_obj.conn_id, trans_obj.did)

        # Delete connection if we have created it to
        # cancel the transaction
        if delete_connection:
            manager.release(did=trans_obj.did)
    else:
        status = False
        result = SERVER_CONNECTION_CLOSED
    return status, result


@blueprint.route(
    '/cancel/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='cancel_transaction'
)
@pga_login_required
def cancel_transaction(trans_id):
    """
    This method is used to cancel the running transaction

    Args:
        trans_id: unique transaction id
    """
    is_error, grid_data = _check_for_transaction_before_cancel(trans_id)
    if is_error:
        return make_json_response(
            success=0,
            errormsg=ERROR_MSG_TRANS_ID_NOT_FOUND,
            info='DATAGRID_TRANSACTION_REQUIRED', status=404)

    # Fetch the object for the specified transaction id.
    # Use pickle.loads function to get the command object
    session_obj = grid_data[str(trans_id)]
    trans_obj = pickle.loads(session_obj['command_obj'])

    if trans_obj is not None and session_obj is not None:

        # Fetch the main connection object for the database.
        try:
            manager = get_driver(
                PG_DEFAULT_DRIVER).connection_manager(trans_obj.sid)
            conn = manager.connection(**({"database": trans_obj.dbname}
                                         if trans_obj.dbname is not None
                                         else {"did": trans_obj.did}))

        except Exception as e:
            return internal_server_error(errormsg=str(e))

        delete_connection = False

        # Connect to the Server if not connected.
        if not conn.connected():
            status, msg = conn.connect()
            if not status:
                return internal_server_error(errormsg=str(msg))
            delete_connection = True

        status, result = _check_and_cancel_transaction(trans_obj,
                                                       delete_connection, conn,
                                                       manager)
        if not status:
            return internal_server_error(errormsg=result)
    else:
        status = False
        result = gettext(
            'Either transaction object or session object not found.')

    return make_json_response(
        data={
            'status': status, 'result': result
        }
    )


@blueprint.route(
    '/object/get/<int:trans_id>',
    methods=["GET"], endpoint='get_object_name'
)
@pga_login_required
def get_object_name(trans_id):
    """
    This method is used to get the object name

    Args:
        trans_id: unique transaction id
    """

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:
        res = trans_obj.object_name
    else:
        status = False
        res = error_msg

    return make_json_response(data={'status': status, 'result': res})


def check_and_upgrade_to_qt(trans_id, connect):
    is_error = False
    errmsg = None

    if 'gridData' in session and str(trans_id) in session['gridData']:
        data = pickle.loads(session['gridData'][str(trans_id)]['command_obj'])
        if data.object_type in ['table', 'foreign_table', 'view', 'mview']:
            manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(
                data.sid)
            default_conn = manager.connection(conn_id=data.conn_id,
                                              did=data.did)
            kwargs = {
                'user': default_conn.manager.user,
                'role': default_conn.manager.role,
                'password': default_conn.manager.password,
                'conn_id': data.conn_id
            }
            is_error, errmsg, _, _ = _init_sqleditor(
                trans_id, connect, data.sgid, data.sid, data.did,
                **kwargs)

    return is_error, errmsg


def set_pref_options(trans_id, operation):
    if request.data:
        _data = json.loads(request.data)
    else:
        _data = request.args or request.form

    connect = 'connect' in request.args and request.args['connect'] == '1'

    is_error, errmsg = check_and_upgrade_to_qt(trans_id, connect)
    if is_error:
        return make_json_response(success=0, errormsg=errmsg,
                                  info=ERROR_MSG_FAIL_TO_PROMOTE_QT,
                                  status=404)

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if (status and conn is not None and
            trans_obj is not None and session_obj is not None):

        res = None

        if operation == 'auto_commit':
            # Call the set_auto_commit method of transaction object
            trans_obj.set_auto_commit(_data)
        elif operation == 'auto_rollback':
            trans_obj.set_auto_rollback(_data)
        elif operation == 'server_cursor':
            trans_obj.set_server_cursor(_data)

        # As we changed the transaction object we need to
        # restore it and update the session variable.
        session_obj['command_obj'] = pickle.dumps(trans_obj, -1)
        update_session_grid_transaction(trans_id, session_obj)
    else:
        status = False
        res = error_msg

    return make_json_response(data={'status': status, 'result': res})


@blueprint.route(
    '/auto_commit/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='auto_commit'
)
@pga_login_required
def set_auto_commit(trans_id):
    """
    This method is used to set the value for auto commit .

    Args:
        trans_id: unique transaction id
    """
    return set_pref_options(trans_id, 'auto_commit')


@blueprint.route(
    '/auto_rollback/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='auto_rollback'
)
@pga_login_required
def set_auto_rollback(trans_id):
    """
    This method is used to set the value for auto rollback .

    Args:
        trans_id: unique transaction id
    """
    return set_pref_options(trans_id, 'auto_rollback')


@blueprint.route(
    '/server_cursor/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='server_cursor'
)
@pga_login_required
def set_server_cursor(trans_id):
    """
    This method is used to set the value for server cursor.

    Args:
        trans_id: unique transaction id
    """
    return set_pref_options(trans_id, 'server_cursor')


@blueprint.route(
    '/autocomplete/<int:trans_id>',
    methods=["PUT", "POST"], endpoint='autocomplete'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def auto_complete(trans_id):
    """
    This method implements the autocomplete feature.

    Args:
        trans_id: unique transaction id
    """
    full_sql = ''
    text_before_cursor = ''

    if request.data:
        data = json.loads(request.data)
    else:
        data = request.args or request.form

    if len(data) > 0:
        full_sql = data[0]
        text_before_cursor = data[1]

    # Working out the suggestions means parsing both texts in full, which
    # takes longer the longer they are (and longer still on some crafted
    # input), so offer no suggestions for very long text rather than let
    # one request hold up the server.
    max_len = config.AUTOCOMPLETE_MAX_QUERY_LENGTH
    if max_len and (len(full_sql) > max_len or
                    len(text_before_cursor) > max_len):
        return make_json_response(data={'status': True, 'result': {}})

    connect = 'connect' in request.args and request.args['connect'] == '1'

    is_error, errmsg = check_and_upgrade_to_qt(trans_id, connect)
    if is_error:
        return make_json_response(success=0, errormsg=errmsg,
                                  info=ERROR_MSG_FAIL_TO_PROMOTE_QT,
                                  status=404)

    # Check the transaction and connection status
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id, auto_comp=True)

    if isinstance(error_msg, Response):
        return error_msg

    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(success=0, errormsg=error_msg,
                                  info='DATAGRID_TRANSACTION_REQUIRED',
                                  status=404)

    if status and conn is not None and \
            trans_obj is not None and session_obj is not None:

        with sqleditor_close_session_lock:
            ac_key = _auto_complete_key(trans_id)
            auto_complete_obj = auto_complete_objects.get(ac_key)
            # Only reuse the cached object if it was built on the very
            # connection that this session's transaction uses now.
            if auto_complete_obj is None or auto_complete_obj.conn is not conn:
                # Create object of SQLAutoComplete class and pass
                # connection object
                auto_complete_obj = \
                    SQLAutoComplete(sid=trans_obj.sid, did=trans_obj.did,
                                    conn=conn)
                auto_complete_objects[ac_key] = auto_complete_obj

            # # Get the auto completion suggestions.
            res = auto_complete_obj.get_completions(full_sql,
                                                    text_before_cursor)
    else:
        status = False
        res = error_msg

    return make_json_response(data={'status': status, 'result': res})


# Python codec names that are not IANA charset labels. utf-8-sig maps to
# utf-8 because its BOM is part of the body.
_CHARSET_LABELS = {
    'utf-8-sig': 'utf-8',
    'utf-16-le': 'utf-16le',
    'utf-16-be': 'utf-16be',
    'utf-32-le': 'utf-32le',
    'utf-32-be': 'utf-32be',
    'ascii': 'us-ascii',
    'euc_jp': 'euc-jp',
    'euc_kr': 'euc-kr',
    'iso2022_jp': 'iso-2022-jp',
    'big5hkscs': 'big5-hkscs',
    'cp932': 'windows-31j',
    'cp437': 'ibm437',
    'cp850': 'ibm850',
    'cp866': 'ibm866',
    'mac-roman': 'macintosh',
}


def charset_label(codec_name):
    """Return the charset label to send for a canonical codec name."""
    if codec_name in _CHARSET_LABELS:
        return _CHARSET_LABELS[codec_name]
    match = re.fullmatch(r'cp(125[0-8]|874)', codec_name)
    if match:
        return 'windows-' + match.group(1)
    match = re.fullmatch(r'iso8859-(\d+)', codec_name)
    if match:
        return 'iso-8859-' + match.group(1)
    return codec_name


@blueprint.route(
    '/query_tool/download/<int:trans_id>',
    methods=["POST"],
    endpoint='query_tool_download'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def start_query_download_tool(trans_id):
    (status, error_msg, sync_conn, trans_obj,
     session_obj) = check_transaction_status(trans_id)

    if not status or sync_conn is None or trans_obj is None or \
            session_obj is None:
        return internal_server_error(
            errormsg=TRANSACTION_STATUS_CHECK_FAILED
        )

    data = request.values if request.values else request.get_json(silent=True)
    if data is None:
        return make_json_response(
            status=410,
            success=0,
            errormsg=gettext(
                "Could not find the required parameter (query)."
            )
        )

    result_cursor, response = _get_requested_result(sync_conn, data)
    if response is not None:
        return response

    try:
        sql = None
        query_commited = data.get('query_commited', False)
        # Iterate through CombinedMultiDict to find query.
        for key, value in data.items():
            if key == 'query':
                sql = value
            if key == 'query_commited':
                query_commited = (
                    value.lower() in ('true', '1') if isinstance(
                        value, str) else value
                )
        if result_cursor is not None:
            # The rows are read from the result set. The script it is from
            # must not be run again, as it may well change data.
            sql = None
            query_commited = False
        elif sync_conn.rows_truncated:
            # Running the query again would return the rows left out.
            query_commited = False
        elif not sql:
            sql = trans_obj.get_sql(sync_conn)
        if sql and query_commited:
            if trans_obj.server_cursor:
                sync_conn.release_async_cursor()
                sync_conn.execute_void("BEGIN;")
            # Re-execute the query to ensure the latest data is included,
            # showing bytea the way it was when the query was run.
            sync_conn.execute_async(
                sql, server_cursor=trans_obj.server_cursor,
                bytea_as_hex=sync_conn.async_bytea_as_hex)
        # This returns generator of records.
        status, gen, conn_obj = \
            sync_conn.execute_on_server_as_csv(
                records=DOWNLOAD_BATCH_SIZE, result_cursor=result_cursor)

        if trans_obj.server_cursor and query_commited:
            sync_conn.execute_void("COMMIT;")

        if not status:
            return make_json_response(
                data={
                    'status': status, 'result': gen
                }
            )

        # Output format: csv (default), json or xml.
        data_format = (data.get('format') or 'csv').lower()
        if data_format not in ('csv', 'json', 'xml'):
            data_format = 'csv'

        # Encoding and BOM apply to the CSV/text output only; the structured
        # formats are always emitted as UTF-8.
        if data_format == 'csv':
            output_encoding = blueprint.csv_output_encoding.get() or 'utf-8'
            add_bom = blueprint.csv_add_bom.get()
        else:
            output_encoding = 'utf-8'
            add_bom = False
        # Validate the (free-text, user-configurable) encoding up front so
        # an invalid codec returns a clean 400 here, rather than raising a
        # LookupError mid-stream after the 200 Response has been returned.
        # Carry on with the codec's canonical name rather than the raw text:
        # lookup() accepts aliases ('u8'), case and stray whitespace, and
        # the BOM decisions and the charset header below need the real name.
        try:
            output_encoding = codecs.lookup(output_encoding).name
        except LookupError:
            return make_json_response(
                status=400,
                success=0,
                errormsg=gettext(
                    "Unknown output encoding '{0}'."
                ).format(output_encoding)
            )

        is_utf = output_encoding.startswith('utf')
        # The 'utf-16' and 'utf-32' codecs (without an explicit endianness
        # suffix) and 'utf-8-sig' emit their own BOM, so we must not
        # hand-prepend one too; doing so would produce two BOMs and corrupt
        # the output. The explicit-endian forms (utf-16-le/-be,
        # utf-32-le/-be) and utf-8 do not self-emit a BOM, so for those we
        # keep writing it ourselves.
        codec_self_emits_bom = output_encoding in (
            'utf-16', 'utf-32', 'utf-8-sig')

        str_gen = gen(conn_obj,
                      trans_obj,
                      quote=blueprint.csv_quoting.get(),
                      quote_char=blueprint.csv_quote_char.get(),
                      field_separator=blueprint.csv_field_separator.get(),
                      replace_nulls_with=blueprint.replace_nulls_with.get(),
                      data_format=data_format)

        # Encode incrementally rather than a chunk at a time. The codecs
        # that emit their own BOM do so on every encode() call, so encoding
        # each chunk on its own would put a BOM at the head of every chunk
        # rather than once at the head of the file; an incremental encoder
        # emits it once and then keeps going.
        encoder = codecs.getincrementalencoder(output_encoding)(
            errors='replace')

        def encoded_gen(text_gen):
            is_first_chunk = True
            for chunk in text_gen:
                if is_first_chunk:
                    is_first_chunk = False
                    # Only hand-prepend a BOM when the codec does not emit
                    # one itself, otherwise we'd end up with two BOMs.
                    if add_bom and is_utf and not codec_self_emits_bom:
                        chunk = '\ufeff' + chunk
                yield encoder.encode(chunk)

            trailing = encoder.encode('', True)
            if trailing:
                yield trailing

        if data_format == 'json':
            base_mimetype = 'application/json'
        elif data_format == 'xml':
            base_mimetype = 'application/xml'
        elif blueprint.csv_field_separator.get() == ',':
            base_mimetype = 'text/csv'
        else:
            base_mimetype = 'text/plain'

        r = Response(
            encoded_gen(str_gen),
            content_type='{0}; charset={1}'.format(
                base_mimetype, charset_label(output_encoding))
        )

        import time
        if data_format == 'csv':
            extn = 'csv' if blueprint.csv_field_separator.get() == ',' \
                else 'txt'
        else:
            extn = data_format
        filename = data['filename'] if data.get('filename', '') != "" else \
            '{0}.{1}'.format(int(time.time()), extn)

        # Werkzeug will only put latin-1 in a header, so a name it cannot
        # encode needs an ASCII stand-in. RFC 6266 lets us send the real name
        # alongside it as filename*, so rather than losing the name entirely
        # we offer both and let the client prefer the latter. The fallback
        # follows the chosen format rather than always claiming to be a CSV.
        ascii_filename = filename
        try:
            filename.encode('latin-1', 'strict')
        except UnicodeEncodeError:
            ascii_filename = 'download.{0}'.format(extn)

        # RFC 6266 requires the quoted form for anything with a space or a
        # separator character in it, which a user supplied name can easily
        # have.
        disposition = 'attachment; filename="{0}"'.format(
            ascii_filename.replace('\\', '\\\\').replace('"', '\\"'))
        if ascii_filename != filename:
            disposition += "; filename*=UTF-8''{0}".format(
                url_quote(filename, safe=''))

        r.headers["Content-Disposition"] = disposition

        return r
    except (ConnectionLost, SSHTunnelConnectionLost):
        raise
    except Exception as e:
        current_app.logger.error(e)
        err_msg = "Error: {0}".format(
            e.strerror if hasattr(e, 'strerror') else str(e))
        return internal_server_error(errormsg=err_msg)


@blueprint.route(
    '/download_binary_data/<int:trans_id>',
    methods=["POST"], endpoint='download_binary_data'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def download_binary_data(trans_id):
    """
    This method is used to download binary data.
    """

    (status, error_msg, conn, trans_obj,
     session_obj) = check_transaction_status(trans_id)

    if isinstance(error_msg, Response):
        return error_msg
    if error_msg == ERROR_MSG_TRANS_ID_NOT_FOUND:
        return make_json_response(
            success=0,
            errormsg=error_msg,
            info='DATAGRID_TRANSACTION_REQUIRED',
            status=404
        )

    if not status or conn is None or trans_obj is None or \
            session_obj is None:
        return internal_server_error(
            errormsg=TRANSACTION_STATUS_CHECK_FAILED
        )

    data = request.values if request.values else request.get_json(silent=True)
    if data is None:
        return make_json_response(
            status=410,
            success=0,
            errormsg=gettext(
                "Could not find the required parameters (rowpos, colpos)."
            )
        )

    cur, response = _get_requested_result(conn, data)
    if response is not None:
        return response
    if cur is None:
        cur = conn._Connection__async_cursor
    if cur is None:
        return internal_server_error(
            errormsg=gettext('No active result cursor.')
        )

    binary_data = conn.download_binary_data(cur, data)

    # The error, if the cell could not be read.
    if isinstance(binary_data, Response):
        return binary_data

    if binary_data is None:
        return bad_request(
            errormsg=gettext('The selected cell contains NULL.')
        )

    return send_file(
        BytesIO(binary_data),
        as_attachment=True,
        download_name='binary_data',
        mimetype='application/octet-stream'
    )


@blueprint.route(
    '/status/<int:trans_id>',
    methods=["GET"],
    endpoint='connection_status'
)
@pga_login_required
def query_tool_status(trans_id):
    """
    The task of this function to return the status of the current connection
    used in query tool instance with given transaction ID.
    Args:
        trans_id: Transaction ID

    Returns:
        Response with the connection status

        Psycopg Status Code Mapping:
        -----------------------------
        TRANSACTION_STATUS_IDLE     = 0
        TRANSACTION_STATUS_ACTIVE   = 1
        TRANSACTION_STATUS_INTRANS  = 2
        TRANSACTION_STATUS_INERROR  = 3
        TRANSACTION_STATUS_UNKNOWN  = 4
    """
    (status, error_msg, conn, trans_obj,
     session_obj) = check_transaction_status(trans_id)

    if not status and error_msg and isinstance(error_msg, str):
        return internal_server_error(
            errormsg=error_msg
        )

    if conn and trans_obj and session_obj:
        status = conn.transaction_status()

        if status is not None:
            # Check for the asynchronous notifies statements.
            notifies = conn.get_notifies()

            return make_json_response(
                data={
                    'status': status,
                    'message': gettext(
                        CONNECTION_STATUS_MESSAGE_MAPPING.get(status),
                    ),
                    'notifies': notifies
                }
            )
        else:
            return internal_server_error(
                errormsg=TRANSACTION_STATUS_CHECK_FAILED
            )
    else:
        return internal_server_error(
            errormsg=TRANSACTION_STATUS_CHECK_FAILED
        )


@blueprint.route(
    '/filter_dialog/<int:trans_id>',
    methods=["GET"], endpoint='get_filter_data'
)
@pga_login_required
def get_filter_data(trans_id):
    """
    This method is used to get all the columns for data sorting dialog.

    Args:
        trans_id: unique transaction id
    """

    status, error_msg, conn, trans_obj, session_ob = \
        check_transaction_status(trans_id)

    return FilterDialog.get(status, error_msg, conn, trans_obj, session_ob)


@blueprint.route(
    '/get_server_connection/<int:sgid>/<int:sid>',
    methods=["GET"], endpoint='_check_server_connection_status'
)
@pga_login_required
def _check_server_connection_status(sgid, sid=None):
    """
    This function returns the server connection details
    """
    try:
        driver = get_driver(PG_DEFAULT_DRIVER)
        from pgadmin.browser.server_groups.servers import \
            server_icon_and_background
        server = get_server(sid)
        if server is None:
            return make_json_response(
                status=410, success=0,
                errormsg=gettext(
                    "Could not find the required server.")
            )

        manager = driver.connection_manager(server.id)
        conn = manager.connection()
        connected = conn.connected()

        msg = "Success"
        return make_json_response(
            data={
                'status': True,
                'msg': msg,
                'result': {
                    'server': connected
                }
            }
        )

    except (ConnectionLost, SSHTunnelConnectionLost, CryptKeyMissing):
        raise
    except Exception as e:
        current_app.logger.exception(e)
        return make_json_response(
            data={
                'status': False,
                'msg': ERROR_FETCHING_DATA,
                'result': {
                    'server': False
                }
            }
        )


@blueprint.route(
    '/new_connection_dialog/<int:sgid>/<int:sid>',
    methods=["GET"], endpoint='get_new_connection_data'
)
@blueprint.route(
    '/new_connection_dialog',
    methods=["GET"], endpoint='get_new_connection_servers'
)
@pga_login_required
def get_new_connection_data(sgid=None, sid=None):
    """
    This method is used to get required data for get new connection.
    :extract_sql_from_network_parameters,
    """
    try:
        driver = get_driver(PG_DEFAULT_DRIVER)
        from pgadmin.browser.server_groups.servers import \
            server_icon_and_background
        server_groups = get_server_groups_for_user()
        server_group_data = {server_group.name: [] for server_group in
                             server_groups}
        servers = get_user_server_query().filter(
            Server.is_adhoc == 0)

        for server in servers:
            manager = driver.connection_manager(server.id)
            conn = manager.connection()
            connected = conn.connected()
            group_name = server.servergroup.name
            # The group the Object Explorer lists the server under, which
            # for a shared server is the owner's, not the one in this
            # user's overlay.
            group_id = server.servergroup_id
            # A user who does not own a shared server is shown their own
            # view of it, never the owner's credentials.
            server = driver._manager_source(server)
            server_group_data[group_name].append({
                'label': server.name,
                "value": server.id,
                'sgid': group_id,
                'image': server_icon_and_background(connected, manager,
                                                    server),
                'fgcolor': server.fgcolor,
                'bgcolor': server.bgcolor,
                'host': server.host,
                'port': server.port,
                'service': server.service,
                'connection_params':
                    convert_connection_parameter(server.connection_params),
                'connected': connected})

        msg = "Success"
        return make_json_response(
            data={
                'status': True,
                'msg': msg,
                'result': {
                    'server_list': server_group_data
                }
            }
        )

    except (ConnectionLost, SSHTunnelConnectionLost, CryptKeyMissing):
        raise
    except Exception as e:
        current_app.logger.exception(e)
        return make_json_response(
            data={
                'status': False,
                'msg': ERROR_FETCHING_DATA,
                'result': {
                    'server_list': []
                }
            }
        )


@blueprint.route(
    '/new_connection_database/<int:sgid>/<int:sid>',
    methods=["GET"], endpoint='get_new_connection_database'
)
@pga_login_required
def get_new_connection_database(sgid, sid=None):
    """
    This method is used to get required data for get new connection.
    :extract_sql_from_network_parameters,
    """
    try:
        database_list = []
        from pgadmin.utils.driver import get_driver
        manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(sid)
        conn = manager.connection()
        if conn.connected():
            is_connected = True
        else:
            is_connected = False
        if is_connected:
            if sid:
                template_path = 'databases/sql/#{0}#'.format(manager.version)
                last_system_oid = 0

                db_disp_res, params = get_db_disp_restriction(manager)
                sql = render_template(
                    "/".join([template_path, _NODES_SQL]),
                    last_system_oid=last_system_oid,
                    db_restrictions=db_disp_res
                )
                status, databases = conn.execute_dict(sql, params)
                _db = manager.db
                database_list = [
                    {
                        'label': database['name'],
                        'value': database['did'],
                        'selected': True if database['name'] == _db else False
                    } for database in databases['rows']]
            else:
                status = False

            msg = "Success"
            return make_json_response(
                data={
                    'status': status,
                    'msg': msg,
                    'result': {
                        'data': database_list,
                    }
                }
            )
        else:
            return make_json_response(
                data={
                    'status': False,
                    'msg': SERVER_CONNECTION_CLOSED,
                    'result': {
                        'database_list': [],
                    }
                }
            )
    except (ConnectionLost, SSHTunnelConnectionLost, CryptKeyMissing):
        raise
    except Exception as e:
        current_app.logger.exception(e)
        return make_json_response(
            data={
                'status': False,
                'msg': ERROR_FETCHING_DATA,
                'result': {
                    'database_list': [],
                }
            }
        )


@blueprint.route(
    '/new_connection_user/<int:sgid>/<int:sid>',
    methods=["GET"], endpoint='get_new_connection_user'
)
@pga_login_required
def get_new_connection_user(sgid, sid=None):
    """
    This method is used to get required data for get new connection.
    :extract_sql_from_network_parameters,
    """
    try:
        from pgadmin.utils.driver import get_driver
        manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(sid)
        conn = manager.connection()
        user_list = []
        if conn.connected():
            is_connected = True
        else:
            is_connected = False
        if is_connected:
            if sid:
                sql_path = 'roles/sql/#{0}#'.format(manager.version)
                status, users = conn.execute_2darray(
                    render_template(sql_path + _NODES_SQL)
                )
                _user = manager.user
                user_list = [
                    {'value': user['rolname'], 'label': user['rolname'],
                     'selected': True if user['rolname'] == _user else False}
                    for user in users['rows'] if user['rolcanlogin']]
            else:
                status = False

            msg = "Success"
            return make_json_response(
                data={
                    'status': status,
                    'msg': msg,
                    'result': {
                        'data': user_list,
                    }
                }
            )
        else:
            return make_json_response(
                data={
                    'status': False,
                    'msg': SERVER_CONNECTION_CLOSED,
                    'result': {
                        'user_list': [],
                    }
                }
            )
    except (ConnectionLost, SSHTunnelConnectionLost, CryptKeyMissing):
        raise
    except Exception as e:
        current_app.logger.exception(e)
        return make_json_response(
            data={
                'status': False,
                'msg': 'Unable to fetch data.',
                'result': {
                    'user_list': [],
                }
            }
        )


@blueprint.route(
    '/new_connection_role/<int:sgid>/<int:sid>',
    methods=["GET"], endpoint='get_new_connection_role'
)
@pga_login_required
def get_new_connection_role(sgid, sid=None):
    """
    This method is used to get required data for get new connection.
    :extract_sql_from_network_parameters,
    """
    try:
        from pgadmin.utils.driver import get_driver
        manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(sid)
        conn = manager.connection()
        role_list = []
        if conn.connected():
            is_connected = True
        else:
            is_connected = False
        if is_connected:
            if sid:
                sql_path = 'roles/sql/#{0}#'.format(manager.version)
                status, roles = conn.execute_2darray(
                    render_template(sql_path + _NODES_SQL)
                )
                role_list = [
                    {'value': role['rolname'], 'label': role['rolname']} for
                    role in roles['rows']]
            else:
                status = False

            msg = "Success"
            return make_json_response(
                data={
                    'status': status,
                    'msg': msg,
                    'result': {
                        'data': role_list,
                    }
                }
            )
        else:
            return make_json_response(
                data={
                    'status': False,
                    'msg': SERVER_CONNECTION_CLOSED,
                    'result': {
                        'user_list': [],
                    }
                }
            )
    except (ConnectionLost, SSHTunnelConnectionLost, CryptKeyMissing):
        raise
    except Exception as e:
        current_app.logger.exception(e)
        return make_json_response(
            data={
                'status': False,
                'msg': 'Unable to fetch data.',
                'result': {
                    'user_list': [],
                }
            }
        )


@blueprint.route(
    '/connect_server/<int:sid>',
    methods=["POST"],
    endpoint="connect_server"
)
@pga_login_required
def connect_server(sid):
    # Check if server is already connected then no need to reconnect again.
    server = get_server(sid)
    if server is None:
        return make_json_response(
            status=410, success=0,
            errormsg=gettext("Could not find the required server.")
        )

    # When the Query Tool switches to a connection made as a different user
    # or role, connecting the server itself would prompt for the server's
    # own user's password, which that user may not know, so leave the
    # server as it is.
    if not _connects_as_server_user(server):
        return make_json_response(
            success=1,
            info=gettext("Server connection not required."),
            data={}
        )

    driver = get_driver(PG_DEFAULT_DRIVER)
    manager = driver.connection_manager(sid)

    conn = manager.connection()
    if conn.connected():
        # The server's primary connection is already established.  However,
        # individual tools (Query Tool, View/Edit Data, etc.) open their own
        # connections and, when the password is not saved, rely on the
        # password cached on the server manager.  If that cached password is
        # missing (e.g. it was never persisted, or the tab was restored from
        # a workspace) the tool prompts for the password.  Make sure the
        # password the user just entered at that prompt is cached here so the
        # tool's connection can use it, instead of being discarded and
        # re-prompted in a loop.
        _cache_manager_password_from_request(manager, server)
        return make_json_response(
            success=1,
            info=gettext("Server connected."),
            data={}
        )

    view = SchemaDiffRegistry.get_node_view('server')
    return view.connect(
        server.servergroup_id, sid
    )


def _connects_as_server_user(server):
    """
    Return whether the user and role supplied with the current request (if
    any) are the ones the server itself connects with.  A request that does
    not supply a user is treated as connecting as the server's own user, so
    callers that do not pass one behave as they always have.

    An empty role matches, since a connection opened without a role falls
    back to the server's configured role.
    """
    data = request.form
    if not data and request.data:
        try:
            data = json.loads(request.data)
        except ValueError:
            data = {}
    if not hasattr(data, 'get') or 'user' not in data:
        return True

    if server.shared and server.user_id != current_user.id:
        # Import here to avoid circular dependency
        from pgadmin.browser.server_groups.servers import ServerModule
        shared_server = ServerModule.get_shared_server(
            server, server.servergroup_id)
        server = ServerModule.get_shared_server_properties(
            server, shared_server)

    user = data.get('user') or None
    role = data.get('role') or None
    return user == (server.username or None) and \
        role in (None, server.role or None)


def _cache_manager_password_from_request(manager, server=None):
    """
    Cache the password supplied with the current request (from a tool's
    password prompt) onto the server manager, so that connections opened by
    tools such as the Query Tool can reuse it without prompting again.

    This is a no-op when no password is supplied or when the encryption key
    is unavailable.  When a password is supplied it overwrites any cached
    password, so a freshly entered credential (e.g. a regenerated, short-lived
    cloud auth token) takes effect immediately.

    When "Save Password" is requested and allowed, the freshly entered
    password is also persisted to the server record (overwriting any stale
    stored ciphertext).  Without this, a rotated/regenerated password entered
    at the prompt would work for the current session only and the tool would
    keep re-using the stale saved password and re-prompt on the next
    connection.

    This is best-effort: any failure (including malformed request data) is
    logged and swallowed so it never turns the caller's "Server connected"
    response into a 500 error.
    """
    try:
        if request.form:
            data = request.form
        elif request.data:
            data = json.loads(request.data)
        else:
            return

        password = data.get('password', None)
        if not password:
            return

        crypt_key_present, crypt_key = get_crypt_key()
        if not crypt_key_present:
            return

        # This request never actually uses `password` to open a connection
        # (the manager's primary connection was already established
        # beforehand), so it must be validated against the server before
        # caching it on the manager or persisting it -- otherwise a typo at
        # the prompt would silently replace a working password, for the
        # current session as well as in durable storage.
        if not _password_is_valid(manager, password):
            return

        enc_password = encrypt(password, crypt_key)
        manager._update_password(enc_password)
        manager.update_session()

        if server is None or not ALLOW_SAVE_PASSWORD:
            return

        save_password_provided = 'save_password' in data
        save_password = str_to_bool(data.get('save_password', False))

        # Persist the freshly entered password if the user asked to save
        # it, so the stale stored ciphertext is replaced. An explicit
        # false instead clears any previously saved credential -- mirrors
        # the same "Save Password" opt-out handling in
        # browser.server_groups.servers.ServerNode.connect -- so
        # unchecking the box here doesn't leave a stale saved password.
        # The session flag is false when the encryption key only lasts for
        # this session (e.g. server mode with OAuth2/Kerberos/webserver auth
        # and no master password); a password saved then couldn't be
        # decrypted at the next login.
        if save_password and session.get('allow_save_password', False):
            _persist_saved_password(server, enc_password)
        elif save_password_provided and not save_password:
            _clear_saved_password(server)
    except Exception as e:
        current_app.logger.exception(e)


def _password_is_valid(manager, password):
    """
    Verify that `password` (plaintext) actually authenticates against the
    server, using a standalone connection that is closed immediately
    afterwards -- it is never registered with the manager.
    """
    import psycopg
    try:
        conn_string = manager.create_connection_string(
            manager.db, manager.user, password)
        test_conn = psycopg.Connection.connect(
            conn_string, connect_timeout=10)
        test_conn.close()
        return True
    except psycopg.Error as e:
        current_app.logger.info(
            'Not persisting the re-entered password: it failed '
            f'validation against the server.\nError: {e}'
        )
        return False


def _get_save_password_target(server):
    """
    Return the record ("save_password"/"password" live on the owned Server
    row, or on the current user's SharedServer row for a shared server they
    don't own).
    """
    from pgadmin.browser.server_groups.servers import (
        ServerModule, _is_non_owner)

    if _is_non_owner(server):
        shared_server = ServerModule.get_shared_server(
            server, server.servergroup_id)
        if shared_server is not None:
            return shared_server
    return server


def _persist_saved_password(server, enc_password):
    """
    Persist the encrypted password to the server record (owned or shared),
    replacing any stale stored ciphertext.
    """
    from pgadmin.model import db

    target = _get_save_password_target(server)
    setattr(target, 'save_password', 1)
    setattr(target, 'password', enc_password)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def _clear_saved_password(server):
    """
    Clear a previously saved password on the owned or shared server record,
    so an explicit "Save Password" opt-out doesn't leave a stale saved
    credential behind.
    """
    from pgadmin.model import db

    target = _get_save_password_target(server)
    if not target.save_password:
        return

    setattr(target, 'save_password', 0)
    setattr(target, 'password', None)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


@blueprint.route(
    '/filter_dialog/<int:trans_id>',
    methods=["PUT"], endpoint='set_filter_data'
)
@permissions_required(AllPermissionTypes.tools_query_tool)
@pga_login_required
def set_filter_data(trans_id):
    """
    This method is used to update the columns for data sorting dialog.

    Args:
        trans_id: unique transaction id
    """

    status, error_msg, conn, trans_obj, session_ob = \
        check_transaction_status(trans_id)

    return FilterDialog.save(
        status, error_msg, conn, trans_obj, session_ob,
        request=request,
        trans_id=trans_id
    )


@blueprint.route(
    '/query_history/<int:trans_id>',
    methods=["POST"], endpoint='add_query_history'
)
@pga_login_required
def add_query_history(trans_id):
    """
    This method adds to query history for user/server/database

    Args:
        sid: server id
        did: database id
    """

    _, _, conn, trans_obj, _ = check_transaction_status(trans_id)

    if not trans_obj:
        return make_json_response(
            data={
                'status': False,
            }
        )
    return QueryHistory.save(current_user.id, trans_obj.sid, conn.db,
                             request=request)


@blueprint.route(
    '/query_history/<int:trans_id>',
    methods=["DELETE"], endpoint='clear_query_history'
)
@pga_login_required
def clear_query_history(trans_id):
    """
    This method returns clears history for user/server/database

    Args:
        sid: server id
        did: database id
    """

    _, _, conn, trans_obj, _ = check_transaction_status(trans_id)
    filter_json = request.get_json(silent=True)
    return QueryHistory.clear(current_user.id, trans_obj.sid, conn.db,
                              filter_json)


@blueprint.route(
    '/query_history/<int:trans_id>',
    methods=["GET"], endpoint='get_query_history'
)
@pga_login_required
def get_query_history(trans_id):
    """
    This method returns query history for user/server/database

    Args:
        sid: server id
        did: database id
    """

    _, _, conn, trans_obj, _ = check_transaction_status(trans_id)

    return QueryHistory.get(current_user.id, trans_obj.sid, conn.db)


@blueprint.route(
    '/get_macros/<int:trans_id>',
    methods=["GET"], endpoint='get_macros'
)
@blueprint.route(
    '/get_macros/<int:macro_id>/<int:trans_id>',
    methods=["GET"], endpoint='get_macro'
)
@pga_login_required
def macros(trans_id, macro_id=None, json_resp=True):
    """
    This method is used to get all the columns for data sorting dialog.

    Args:
        trans_id: unique transaction id
        macro_id: Macro id
    """

    _, _, _, _, _ = check_transaction_status(trans_id)

    return get_macros(macro_id, json_resp)


@blueprint.route(
    '/set_macros/<int:trans_id>',
    methods=["PUT"], endpoint='set_macros'
)
@pga_login_required
def update_macros(trans_id):
    """
    This method is used to get all the columns for data sorting dialog.

    Args:
        trans_id: unique transaction id
    """

    _, _, _, _, _ = check_transaction_status(trans_id)

    return set_macros()


@blueprint.route(
    '/get_user_macros',
    methods=["GET"], endpoint='get_user_macros'
)
@pga_login_required
def user_macros(json_resp=True):
    """
    This method is used to fetch all user macros.
    """
    return get_user_macros()

# =============================================================================
# Natural Language Query (NLQ) to SQL
# =============================================================================


@blueprint.route(
    '/nlq/chat/<int:trans_id>/stream',
    methods=["POST"],
    endpoint='nlq_chat_stream'
)
@pgCSRFProtect.exempt
@permissions_required(AllPermissionTypes.tools_query_tool,
                      AllPermissionTypes.tools_ai)
@pga_login_required
def nlq_chat_stream(trans_id):
    """
    Stream NLQ chat response via Server-Sent Events (SSE).

    This endpoint accepts a natural language query and streams back
    the generated SQL query along with progress updates.

    Args:
        trans_id: Transaction ID for the current Query Tool session

    Request Body (JSON):
        message: The natural language query from the user
        conversation_id: Optional ID to continue a conversation
        history: Optional list of previous messages for context

    Returns:
        SSE stream with events:
        - {type: "thinking", message: "..."} - Progress updates
        - {type: "sql", sql: "...", explanation: "..."} - Generated SQL
        - {type: "complete", sql: "...", explanation: "...",
           conversation_id: "..."} - Final response
        - {type: "error", message: "..."} - Error message
    """
    from flask import stream_with_context
    from pgadmin.llm.utils import is_llm_enabled
    from pgadmin.llm.chat import chat_with_database_stream
    from pgadmin.llm.prompts.nlq import NLQ_SYSTEM_PROMPT

    # Check if LLM is configured
    if not is_llm_enabled():
        return make_json_response(
            success=0,
            errormsg=gettext(
                'AI features are not configured. Please configure an LLM '
                'provider in Preferences > AI.'
            )
        )

    # Get session data for this transaction
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if not status:
        return make_json_response(
            success=0,
            errormsg=error_msg or ERROR_MSG_TRANS_ID_NOT_FOUND
        )

    if not conn or not trans_obj:
        return make_json_response(
            success=0,
            errormsg=gettext('Database connection not available.')
        )

    # Parse request data
    data = request.get_json(silent=True) or {}
    user_message = data.get('message', '').strip()
    conversation_id = data.get('conversation_id')
    history_data = data.get('history', [])

    if not user_message:
        return make_json_response(
            success=0,
            errormsg=gettext('Please provide a message.')
        )

    def generate():
        """Generator for SSE events."""
        import secrets as py_secrets
        from pgadmin.llm.models import Message, Role

        try:
            # Send thinking status
            yield _nlq_sse_event({
                'type': 'thinking',
                'message': gettext('Analyzing your request...')
            })

            # Deserialize conversation history if provided
            conversation_history = None
            if history_data:
                conversation_history = []
                for item in (history_data or []):
                    if not isinstance(item, dict):
                        continue
                    role_str = item.get('role', '')
                    content = item.get('content', '')
                    try:
                        role = Role(role_str)
                    except ValueError:
                        continue
                    conversation_history.append(
                        Message(role=role, content=content)
                    )

            # Stream the LLM response with database tools
            response_text = ''
            updated_messages = []
            for item in chat_with_database_stream(
                user_message=user_message,
                sid=trans_obj.sid,
                did=trans_obj.did,
                system_prompt=NLQ_SYSTEM_PROMPT,
                conversation_history=conversation_history
            ):
                if isinstance(item, str):
                    # Text chunk from streaming LLM response
                    yield _nlq_sse_event({
                        'type': 'text_delta',
                        'content': item
                    })
                elif isinstance(item, tuple) and \
                        item[0] == 'tool_use':
                    # Tool execution in progress - reset streaming
                    yield _nlq_sse_event({
                        'type': 'thinking',
                        'message': gettext(
                            'Querying the database...'
                        )
                    })
                elif isinstance(item, tuple) and \
                        item[0] == 'complete':
                    # Final result: ('complete', response_text, messages)
                    response_text = item[1]
                    updated_messages = item[2]

            # Extract SQL from markdown code fences
            sql_blocks = re.findall(
                r'```(?:sql|pgsql|postgresql)\s*\n(.*?)```',
                response_text,
                re.DOTALL | re.IGNORECASE
            )
            sql = ';\n\n'.join(
                block.strip().rstrip(';') for block in sql_blocks
            ) if sql_blocks else None

            # Fallback: try JSON format in case LLM ignored
            # the markdown instruction
            if sql is None:
                try:
                    result = json.loads(response_text.strip())
                    if isinstance(result, dict):
                        sql = result.get('sql')
                except (json.JSONDecodeError, TypeError):
                    pass

            # Generate a conversation ID if not provided
            if not conversation_id:
                new_conversation_id = py_secrets.token_hex(8)
            else:
                new_conversation_id = conversation_id

            # Serialize the conversation history so the client can
            # round-trip it on follow-up turns. Only keep user
            # messages and final assistant responses (no tool calls).
            history = []
            for m in updated_messages:
                if m.role == Role.USER:
                    history.append({
                        'role': m.role.value,
                        'content': m.content,
                    })
                elif m.role == Role.ASSISTANT and not m.tool_calls:
                    history.append({
                        'role': m.role.value,
                        'content': m.content,
                    })

            # Send the final result with full response content
            yield _nlq_sse_event({
                'type': 'complete',
                'sql': sql,
                'content': response_text,
                'conversation_id': new_conversation_id,
                'history': history
            })

        except Exception as e:
            current_app.logger.error(f'NLQ chat error: {str(e)}')
            yield _nlq_sse_event({
                'type': 'error',
                'message': str(e)
            })

    # Create SSE response
    response = Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache, no-store, must-revalidate',
            'Pragma': 'no-cache',
            'Expires': '0',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no',
        }
    )
    response.direct_passthrough = True
    return response


def _nlq_sse_event(data: dict) -> bytes:
    """Format data as an SSE event with padding for buffer flushing.

    Args:
        data: Event data dictionary.

    Returns:
        SSE-formatted bytes.
    """
    json_data = json.dumps(data)
    # Add padding to help flush buffers in WSGI servers
    padding_needed = max(0, 2048 - len(json_data) - 20)
    padding = f": {'.' * padding_needed}\n" if padding_needed > 0 else ""
    return f"{padding}data: {json_data}\n\n".encode('utf-8')


# The top-level keys the EXPLAIN analysis prompt asks the model for.
EXPLAIN_ANALYSIS_KEYS = frozenset(
    ('summary', 'bottlenecks', 'recommendations')
)


def _parse_explain_analysis(response_text):
    """
    Extract the JSON object from an EXPLAIN analysis LLM response.

    Models are asked to return a bare JSON object, but some wrap it in a
    ```json fence, add text before or after it, or prefix it with a
    <think> block. Try the fenced block, then the whole response, then
    each {...} object in the text.

    Only an object with at least one of the keys the prompt asks for is
    accepted, so an unrelated object, such as a plan node quoted in prose,
    is not taken for the analysis.

    Args:
        response_text: The raw text returned by the LLM.

    Returns:
        The parsed dict, or None if no analysis object could be parsed.
    """
    # Drop any reasoning block that local reasoning models put in the
    # response content. A block that is never closed (the model stopped
    # whilst still reasoning) is dropped to the end of the text.
    text = re.sub(
        r'<think>.*?</think>', '', response_text or '', flags=re.DOTALL
    )
    text = re.sub(r'<think>.*', '', text, flags=re.DOTALL).strip()
    candidates = []

    fence_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if fence_match:
        candidates.append(fence_match.group(1).strip())

    candidates.append(text)

    for candidate in candidates:
        try:
            result = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(result, dict) and \
                EXPLAIN_ANALYSIS_KEYS.intersection(result):
            return result

    # Otherwise decode each {...} object in the text on its own, so an
    # unrelated object before the analysis, such as a plan node quoted in
    # prose, does not hide it.
    decoder = json.JSONDecoder()
    start = text.find('{')
    while start != -1:
        try:
            result, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            start = text.find('{', start + 1)
            continue
        if isinstance(result, dict) and \
                EXPLAIN_ANALYSIS_KEYS.intersection(result):
            return result
        start = text.find('{', end)

    return None


@blueprint.route(
    '/explain/analyze/<int:trans_id>/stream',
    methods=["POST"],
    endpoint='explain_analyze_stream'
)
@pgCSRFProtect.exempt
@permissions_required(AllPermissionTypes.tools_query_tool,
                      AllPermissionTypes.tools_ai)
@pga_login_required
def explain_analyze_stream(trans_id):
    """
    Stream AI analysis of an EXPLAIN plan via Server-Sent Events (SSE).

    This endpoint accepts an EXPLAIN plan JSON and the original SQL query,
    then streams back AI-generated performance analysis and recommendations.

    Args:
        trans_id: Transaction ID for the current Query Tool session

    Request Body (JSON):
        plan: The EXPLAIN plan output (JSON format from PostgreSQL)
        sql: The original SQL query that was explained

    Returns:
        SSE stream with events:
        - {type: "thinking", message: "..."} - Progress updates
        - {type: "analysis", bottlenecks: [...], recommendations: [...],
           summary: "..."} - Analysis results
        - {type: "complete", ...} - Final response with full analysis
        - {type: "error", message: "..."} - Error message
    """
    from flask import stream_with_context
    from pgadmin.llm.utils import is_llm_enabled
    from pgadmin.llm.client import get_llm_client
    from pgadmin.llm.models import Message, StopReason
    from pgadmin.llm.prompts.explain import EXPLAIN_ANALYSIS_PROMPT

    # Check if LLM is configured
    if not is_llm_enabled():
        return make_json_response(
            success=0,
            errormsg=gettext(
                'AI features are not configured. Please configure an LLM '
                'provider in Preferences > AI.'
            )
        )

    # Verify transaction exists (for authentication context)
    status, error_msg, conn, trans_obj, session_obj = \
        check_transaction_status(trans_id)

    if not status:
        return make_json_response(
            success=0,
            errormsg=error_msg or ERROR_MSG_TRANS_ID_NOT_FOUND
        )

    # Parse request data
    data = request.get_json(silent=True) or {}
    plan_data = data.get('plan')
    sql_query = data.get('sql', '')

    if not plan_data:
        return make_json_response(
            success=0,
            errormsg=gettext('Please provide an EXPLAIN plan to analyze.')
        )

    def generate():
        """Generator for SSE events."""
        try:
            # Send thinking status
            yield _nlq_sse_event({
                'type': 'thinking',
                'message': gettext('Analyzing query plan...')
            })

            # Format the plan for the LLM. Use compact JSON: indentation
            # adds nothing for the model but, for deeply nested plans,
            # can take up much of a local model's context window.
            plan_json = json.dumps(
                plan_data, separators=(',', ':')
            ) if isinstance(plan_data, (dict, list)) else str(plan_data)

            # Build the user message with plan and SQL
            user_message = f"""Please analyze this PostgreSQL EXPLAIN plan:

```json
{plan_json}
```

Original SQL query:
```sql
{sql_query}
```

Provide your analysis identifying performance bottlenecks and \
optimization recommendations."""

            # Call the LLM
            client = get_llm_client()
            response = client.chat(
                messages=[Message.user(user_message)],
                system_prompt=EXPLAIN_ANALYSIS_PROMPT
            )
            response_text = response.content or ''
            result = _parse_explain_analysis(response_text)

            if result is None and \
                    response.stop_reason == StopReason.MAX_TOKENS:
                # The model hit its output limit part-way through the
                # JSON. Report it rather than showing the cut-off text.
                yield _nlq_sse_event({
                    'type': 'error',
                    'message': gettext(
                        'The AI response was cut off because it reached '
                        'the model\'s token limit, so the analysis could '
                        'not be read. Try a model with a larger context '
                        'window or output limit, or analyze a smaller '
                        'query.'
                    )
                })
                return

            if result is not None:
                bottlenecks = result.get('bottlenecks') or []
                recommendations = result.get('recommendations') or []
                summary = result.get('summary') or ''
            else:
                # If parsing fails, use the raw response as summary
                bottlenecks = []
                recommendations = []
                summary = response_text.strip()

            # Send the final result
            yield _nlq_sse_event({
                'type': 'complete',
                'bottlenecks': bottlenecks,
                'recommendations': recommendations,
                'summary': summary
            })

        except Exception as e:
            current_app.logger.error(f'Explain analysis error: {str(e)}')
            yield _nlq_sse_event({
                'type': 'error',
                'message': str(e)
            })

    # Create SSE response
    response = Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache, no-store, must-revalidate',
            'Pragma': 'no-cache',
            'Expires': '0',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no',
        }
    )
    response.direct_passthrough = True
    return response
