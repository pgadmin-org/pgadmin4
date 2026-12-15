##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A blueprint module implementing the workspace."""
import json
import config
from config import PG_DEFAULT_DRIVER
from flask import request, current_app
from pgadmin.user_login_check import pga_login_required
from flask_babel import gettext
from flask_security import current_user
from pgadmin.utils import PgAdminModule, get_invalid_connection_param_key, \
    ServiceNotAllowed, check_connection_params_allowed
from pgadmin.model import db, Server, SharedServer
from pgadmin.utils.server_access import get_server, get_server_group, \
    get_server_groups_for_user
from pgadmin.utils.driver import get_driver
from pgadmin.utils.ajax import bad_request, make_json_response
from pgadmin.browser.server_groups.servers.utils import (
    is_valid_ipaddress, convert_connection_parameter, check_ssl_fields)
from pgadmin.tools.schema_diff.node_registry import SchemaDiffRegistry
from pgadmin.browser.server_groups.servers.utils import (
    disconnect_from_all_servers, delete_adhoc_servers)
from pgadmin.tools.psql import get_open_psql_connections
from pgadmin.tools.user_management.PgAdminPermissions import \
    AllPermissionTypes

MODULE_NAME = 'workspace'

# Connection parameters that decide which host the connection goes to. They
# override the server's own host/port/service when the connection string is
# built, so a user without the Manage Server permission must not be able to
# set or drop them on a clone of a registered server.
ROUTING_CONNECTION_PARAMS = ('host', 'hostaddr', 'port', 'service')


def _routing_preserved_params(requested, stored):
    """
    Return the connection parameters for a clone made by a user who may not
    register servers: the requested ones, with the routing parameters taken
    from the source server's stored parameters.

    The request may repeat a stored routing parameter, but not set or change
    one; None is returned in that case.
    """
    requested = requested if isinstance(requested, dict) else {}
    stored = stored if isinstance(stored, dict) else {}

    for key in ROUTING_CONNECTION_PARAMS:
        value = requested.get(key)
        if value not in (None, '') and str(value) != str(stored.get(key)):
            return None

    params = {k: v for k, v in requested.items()
              if k not in ROUTING_CONNECTION_PARAMS}
    params.update({k: stored[k] for k in ROUTING_CONNECTION_PARAMS
                   if stored.get(k) is not None})
    return params


def _owned_server_group(data, preferred_gid=None):
    """
    Return the server group an ad hoc server goes in, which the user must
    own, as when creating a server in the server dialog: the one given in
    the request, else preferred_gid if the user owns it, else the user's
    first group. None when there is no such group.
    """
    if 'gid' in data:
        return get_server_group(data['gid'], hide_shared=True)
    group = get_server_group(preferred_gid, hide_shared=True)
    if group is None:
        groups = get_server_groups_for_user(hide_shared=True)
        group = groups[0] if groups else None
    return group


def _not_registered_error():
    return make_json_response(
        success=0,
        status=403,
        errormsg=gettext(
            'You do not have permission to connect to a server that is not '
            'already registered.')
    )


class WorkspaceModule(PgAdminModule):

    def get_exposed_url_endpoints(self):
        """
        Returns:
            list: URL endpoints for Workspace module
        """
        return [
            'workspace.adhoc_connect_server',
            'workspace.layout_changed'
        ]


blueprint = WorkspaceModule(MODULE_NAME, __name__,
                            url_prefix='/misc/workspace')


@blueprint.route("/")
@pga_login_required
def index():
    return bad_request(
        errormsg=gettext('This URL cannot be requested directly.')
    )


@blueprint.route(
    '/adhoc_connect_server',
    methods=["POST"],
    endpoint="adhoc_connect_server"
)
@pga_login_required
def adhoc_connect_server():
    required_args = ['server_name', 'did']

    data = request.form if request.form else json.loads(
        request.data
    )

    # Loop through data and if found any value is blank string then
    # convert it to None as after porting into React, from frontend
    # '' blank string is coming as a value instead of null.
    for item in data:
        if data[item] == '':
            data[item] = None

    # Some fields can be provided with service file so they are optional
    if 'service' in data and not data['service']:
        required_args.extend([
            'host',
            'port',
            'user'
        ])

    for arg in required_args:
        if arg not in data:
            return make_json_response(
                status=410,
                success=0,
                errormsg=gettext(
                    "Could not find the required parameter ({})."
                ).format(arg)
            )

    # convert_connection_parameter() is bidirectional. For a save path we
    # want the storage shape (dict). If the input is already a dict, keep
    # it; otherwise assume frontend list shape and convert.
    raw_params = data.get('connection_params', [])
    if isinstance(raw_params, dict):
        connection_params = raw_params
    else:
        connection_params = convert_connection_parameter(raw_params)

    if connection_params is not None:
        # Refuse a key that is not an exact libpq keyword: make_conninfo()
        # quotes values but not keys, so a key carrying its own
        # "keyword=value" pairs would reach libpq as extra connection
        # directions.
        invalid_key = get_invalid_connection_param_key(connection_params)
        if invalid_key is not None:
            return make_json_response(
                success=0,
                status=400,
                errormsg=gettext(
                    'Invalid connection parameter: {0}').format(invalid_key)
            )

        if 'hostaddr' in connection_params and \
                not is_valid_ipaddress(connection_params['hostaddr']):
            return make_json_response(
                success=0,
                status=400,
                errormsg=gettext('Not a valid Host address')
            )

        # To check ssl configuration
        _, connection_params = check_ssl_fields(connection_params)
        # set the connection params again in the data
        if 'connection_params' in data:
            data['connection_params'] = connection_params

    # The service is looked up in the service file of the account pgAdmin
    # runs as, so in server mode only an allowed one may be used.
    params = dict(connection_params or {})
    if data.get('service', None):
        params['service'] = data['service']
    try:
        check_connection_params_allowed(params)
    except ServiceNotAllowed as e:
        return make_json_response(success=0, status=403, errormsg=str(e))

    # Fetch all the new data in case of non-existing servers
    new_host = data.get('host', None)
    new_port = int(data.get('port', 0))
    new_db = data.get('database_name', None)
    if new_db is None:
        new_db = data.get('did')
    new_username = data.get('user')
    new_role = data.get('role', None)
    new_server_name = data.get('server_name', None)
    new_service = data.get('service', None)

    can_register_server = current_user.has_permission(
        AllPermissionTypes.object_register_server)

    # An earlier ad hoc row may have been created while the user still had
    # the Manage Server permission, for a host that is not registered.
    # Without the permission only registered servers are reused; a new
    # connection goes through the checks below instead.
    reusable = {} if can_register_server else {'is_adhoc': 0}

    try:
        server = None
        if config.CONFIG_DATABASE_URI is not None and \
                len(config.CONFIG_DATABASE_URI) > 0:
            # Filter out all the servers with the below combination.
            servers = Server.query.filter_by(host=new_host,
                                             port=new_port,
                                             maintenance_db=new_db,
                                             username=new_username,
                                             name=new_server_name,
                                             role=new_role,
                                             service=new_service,
                                             user_id=current_user.id,
                                             **reusable
                                             ).all()

            # If found matching servers then compare the connection_params as
            # with external database (PostgreSQL) comparing two json objects
            # are not supported.
            for existing_server in servers:
                if existing_server.connection_params == connection_params:
                    server = existing_server
                    break
        else:
            server = Server.query.filter_by(
                host=new_host, port=new_port,
                maintenance_db=new_db,
                username=new_username,
                name=new_server_name,
                role=new_role,
                service=new_service,
                connection_params=connection_params,
                user_id=current_user.id,
                **reusable
            ).first()

        # If server is none then no server with the above combination is found.
        if server is None:
            # Check if sid is present in data if it is then used that sid.
            if ('sid' in data and data['sid'] is not None and
                    int(data['sid']) > 0):
                server = get_server(data['sid'])
                if server is None:
                    return bad_request(gettext(
                        "Could not find the required server."
                    ))

                # Without the Manage Server permission the clone must reach
                # the same destination as the source: keep the source's
                # stored routing parameters (replacing the stored
                # connection_params below would otherwise drop them) and
                # refuse a request that tries to change them.
                if not can_register_server:
                    connection_params = _routing_preserved_params(
                        connection_params, server.connection_params)
                    if connection_params is None:
                        return _not_registered_error()

                # The clone goes in a group the user owns, not necessarily
                # the source's: a shared server's group belongs to its owner.
                group = _owned_server_group(data, server.servergroup_id)
                if group is None:
                    return bad_request(gettext('Server group not found.'))

                if config.SERVER_MODE and server.shared and \
                        server.user_id != current_user.id:
                    shared_server = SharedServer.query.filter_by(
                        user_id=current_user.id, osid=server.id).first()
                    server = get_driver(
                        PG_DEFAULT_DRIVER)._manager_source(server)
                    server.id = None
                    # The copy carries the owner's password exec command,
                    # which this user must not inherit or run. Keep only
                    # the command they chose themselves, if any; an empty
                    # or unset choice means none, as the clone has no owner
                    # to inherit from.
                    own_name = shared_server.passexec_name \
                        if shared_server else None
                    server.passexec_cmd = None
                    server.passexec_name = own_name or None
                    server.passexec_expiration = \
                        shared_server.passexec_expiration \
                        if own_name else None
                else:
                    # Clone the server object
                    server = server.clone()
                # Set the relationship, not just the column: clone() copies
                # the source's loaded servergroup, which would otherwise put
                # the source's group back on flush.
                server.servergroup = group

                # Server.clone() copies every column from the source row,
                # including user_id/shared/shared_username. When the source
                # is another user's shared server, the clone must not inherit
                # that ownership: force the new adhoc record to belong to the
                # current user and to be private, otherwise a non-owner ends
                # up persisting a cross-tenant, administrator-owned server
                # row.
                server.user_id = current_user.id
                server.shared = False
                server.shared_username = None
                # The clone also inherits the source server's stored
                # credentials; drop them so a non-owner can't persist
                # another user's secret material under their own row.
                server.password = None
                server.save_password = False
                server.tunnel_password = None

                # Replace the following with the new/changed value.
                server.maintenance_db = new_db
                server.username = new_username
                server.role = new_role
                server.connection_params = connection_params
                server.is_adhoc = 1

                db.session.add(server)
                db.session.commit()
            else:
                # Connecting to an arbitrary host that is not already known
                # to the user is equivalent to registering a new server, so
                # it requires the same permission as the Object Explorer.
                if not can_register_server:
                    return _not_registered_error()

                group = _owned_server_group(data)
                if group is None:
                    return bad_request(gettext('Server group not found.'))

                server = Server(
                    user_id=current_user.id,
                    servergroup_id=group.id,
                    name=new_server_name,
                    host=new_host,
                    port=new_port,
                    maintenance_db=new_db,
                    username=new_username,
                    role=new_role,
                    service=new_service,
                    connection_params=connection_params,
                    is_adhoc=1
                )
                db.session.add(server)
                db.session.commit()

        view = SchemaDiffRegistry.get_node_view('server')
        return view.connect(1, server.id, is_qt=False, server=server)
    except Exception as e:
        current_app.logger.exception(e)
        return make_json_response(
            status=410,
            success=0,
            errormsg=str(e)
        )


@blueprint.route(
    '/layout_changed',
    methods=["DELETE"],
    endpoint="layout_changed"
)
@pga_login_required
def layout_changed():
    # if layout is changed from 'Workspace' to 'Classic', disconnect all
    # servers.
    disconnect_from_all_servers()
    delete_adhoc_servers()

    return make_json_response(status=200)


def check_and_delete_adhoc_server(sid):
    """
    This function is used to check for adhoc server and if all Query Tool
    and PSQL connections are closed then delete that server.
    """
    server = get_server(sid)
    if server is None:
        # Server may be deleted or inaccessible; still attempt
        # best-effort cleanup of adhoc state.
        delete_adhoc_servers(sid)
        return
    if not server.is_adhoc:
        return

    # Check PSQL connections. If more connections are open for
    # the given sid return from the function.
    psql_connections = get_open_psql_connections()
    if sid in psql_connections.values():
        return

    # Check Query Tool connections for the given sid
    manager = get_driver(PG_DEFAULT_DRIVER).connection_manager(sid)
    for key, value in manager.connections.items():
        if key.startswith('CONN') and value.connected():
            return

    # Assumption at this point all the Query Tool and PSQL connections
    # is closed, so now we can release the manager
    manager.release()

    # Delete the adhoc server from the pgadmin database
    delete_adhoc_servers(sid)
