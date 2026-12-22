##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Implements Restore Utility"""

import json
import os
import re
import secrets
import subprocess

from flask import render_template, request, current_app, Response
from flask_babel import gettext as _
# This unused import is required as API test cases will fail if we remove it,
# Have to identify the cause and then remove it.
from flask_security import current_user, permissions_required
from pgadmin.user_login_check import pga_login_required
from pgadmin.misc.bgprocess.processes import BatchProcess, IProcessDesc
from pgadmin.utils import PgAdminModule, fs_short_path, does_utility_exist, \
    get_server, filename_with_file_manager_path, utility_conninfo, \
    utility_connection_params, open_utility_file_or_error
from pgadmin.utils.ajax import make_json_response, bad_request, \
    internal_server_error

import config
from config import PG_DEFAULT_DRIVER
from pgadmin.tools.restore.new_database import inspect_archive, \
    ArchiveInspectionError, CatalogQueryError, Refusal, PLAIN, \
    PATH_CREATE, PATH_PRECREATE, TARGET_MODE_NEW, adjust_options, \
    check_options, check_create_privilege, check_plain_file, \
    check_login_inherits_owner, check_restore_role, choose_path, \
    create_target, drop_target, validate_target
from pgadmin.utils.driver.psycopg3.server_manager import DB_STRING
from pgadmin.utils.constants import SERVER_NOT_FOUND, RESTRICT_COMMAND
from pgadmin.tools.user_management.PgAdminPermissions import AllPermissionTypes

# set template path for sql scripts
MODULE_NAME = 'restore'
server_info = {}

# The first psql minor release of each major version that stopped expanding
# backquotes in the argument of \unrestrict (PostgreSQL CVE-2026-18408).
# Before that, a plain-format file can run a shell command through that
# argument despite the \restrict that a plain restore starts with. Major
# version 19 has the fix from its first release (0); majors above this
# table are presumed fixed too, but only once an actual release number is
# known -- a development, beta or release candidate build of any major,
# including one not in this table yet, reports no minor number at all and
# must still be refused. 13 and older never have the fix.
PSQL_UNRESTRICT_FIXED_MINOR = {14: 24, 15: 19, 16: 15, 17: 11, 18: 6, 19: 0}


class RestoreModule(PgAdminModule):
    """
    class RestoreModule():

        It is a utility which inherits PgAdminModule
        class and define methods to load its own
        javascript file.
    """

    LABEL = _('Restore')

    def get_exposed_url_endpoints(self):
        """
        Returns:
            list: URL endpoints for backup module
        """
        return ['restore.create_job', 'restore.utility_exists',
                'restore.archive_info']


# Create blueprint for RestoreModule class
blueprint = RestoreModule(
    MODULE_NAME, __name__, static_url_path=''
)


class RestoreMessage(IProcessDesc):
    def __init__(self, _sid, _bfile, *_args, **_kwargs):
        self.sid = _sid
        self.bfile = _bfile
        self.database = _kwargs['database'] if 'database' in _kwargs else None
        self.cmd = ''
        self.arg_list = None

        def cmd_arg(x):
            if x:
                x = x.replace('\\', '\\\\')
                x = x.replace('"', '\\"')
                x = x.replace('""', '\\"')
                return ' "' + x + '"'
            return ''

        for arg in _args:
            if arg and RESTRICT_COMMAND in arg:
                # Find the index where \restrict ends
                idx = arg.find(RESTRICT_COMMAND) + len(RESTRICT_COMMAND)
                # Keep the prefix and mask everything after it
                masked_arg = arg[:idx + 1] + "x" * (len(arg) - idx - 1)
                self.cmd += cmd_arg(masked_arg)
            elif arg and len(arg) >= 2 and arg.startswith('--'):
                self.cmd += ' ' + arg
            else:
                self.cmd += cmd_arg(arg)

    def get_server_name(self):
        args = self.arg_list
        s = get_server(self.sid)

        if s is None:
            return _("Not available")

        host, port = None, None

        if args and isinstance(args, list):
            def get_arg(val):
                if val in args and args.index(val) + 1 < len(args):
                    return args[args.index(val) + 1]
                return None
            host, port = get_arg('--host'), get_arg('--port')
        else:
            from pgadmin.utils.driver import get_driver
            driver = get_driver(PG_DEFAULT_DRIVER)
            manager = driver.connection_manager(self.sid)

            host = s.host
            port = manager.local_bind_port if manager.use_ssh_tunnel \
                else s.port

        return "{0} ({1})".format(
            s.name,
            ': '.join(map(str, filter(None, [
                '{0}: {1}'.format(_('Service'), s.service)
                if s.service else None,
                host,
                port
            ])))
        ) if (s.service or host or port) else s.name

    @property
    def message(self):
        return _("Restoring backup on the server '{0}'")\
            .format(self.get_server_name())

    @property
    def type_desc(self):
        return _("Restoring backup on the server")

    def details(self, cmd, args):
        self.arg_list = args
        return {
            "message": self.message,
            "cmd": cmd + self.cmd,
            "server": self.get_server_name(),
            "object": getattr(self, 'database', ''),
            "type": _("Restore"),
        }


@blueprint.route("/")
@pga_login_required
def index():
    return bad_request(errormsg=_("This URL cannot be called directly."))


def _get_create_req_data():
    """
    Get data from request for create restore job.
    :return: return data if no error occurred.
    """
    if request.form:
        data = json.loads(request.form['data'])
    else:
        data = json.loads(request.data)

    try:
        filepath = filename_with_file_manager_path(data['file'])
    except Exception as e:
        # strerror is the failure reason without the user's absolute storage
        # path, which str(e) on the OSError would otherwise leak.
        return True, internal_server_error(
            errormsg=getattr(e, 'strerror', None) or str(e)), data, None

    if filepath is None:
        return True, make_json_response(
            status=410,
            success=0,
            errormsg=_("File could not be found.")
        ), data, filepath

    return False, '', data, filepath


def _connect_server(sid):
    """
    Get server object and try to connect with it.
    :param sid: Server ID.
    :return: if not error occurred then return connection data.
    """
    server = get_server(sid)

    if server is None:
        return True, make_json_response(
            success=0,
            errormsg=SERVER_NOT_FOUND
        ), None, None, None, None, None

    # To fetch MetaData for the server
    from pgadmin.utils.driver import get_driver

    driver = get_driver(PG_DEFAULT_DRIVER)
    manager = driver.connection_manager(server.id)
    conn = manager.connection()
    connected = conn.connected()

    if not connected:
        return True, make_json_response(
            success=0,
            errormsg=_("Please connect to the server first.")
        ), driver, manager, conn, connected, server

    return False, '', driver, manager, conn, connected, server


def set_param(key, param, data, args):
    """
    check and add parameter to args list.
    :param key: Key.
    :param param:  Parameter to be add in the args list.
    :param data: Data.
    :param args: args list.
    :return: Return true if key in data else return false.
    """
    if key in data and data[key]:
        args.append(param)
        return True
    return False


def set_value(key, param, data, args, default_value=None):
    """
    Add values to args list if key not present in data set default value.
    :param key: Key.
    :param param: Parameter to be add in the args list.
    :param data: Data.
    :param args: args list.
    :param default_value:  default value flag.
    :return:
    """
    if key in data and data[key] is not None and data[key] != '':
        args.append(param)
        args.append(data[key])
    elif default_value is not None:
        args.append(param)
        args.append(default_value)


def _set_value_with_schema(data, key, args, param, driver, conn):
    """
    Set value if with_schema flag is true.
    :param data: Data.
    :param key: Key.
    :param args: args list.
    :param param: parameter to be add in the args list.
    :param driver: Driver.
    :param conn: connection.
    :return:
    """
    if isinstance(data[key], list):
        s, t = data[key]
        args.extend([
            param,
            driver.qtIdent(
                conn, s
            ) + '.' + driver.qtIdent(conn, t)
        ])
    else:
        for s, o in data[key]:
            args.extend([
                param,
                driver.qtIdent(
                    conn, s
                ) + '.' + driver.qtIdent(conn, o)
            ])


def set_multiple(key, param, data, args, driver, conn, with_schema=True):
    if key in data and \
            len(data[key]) > 0:
        if with_schema:
            # This is temporary
            # Once object tree is implemented then we will use
            # list of tuples 'else' part
            _set_value_with_schema(data, key, args, param, driver, conn)
        else:
            for o in data[key]:
                args.extend([param, o])
        return True
    return False


def get_restore_util_args(data, manager, server, driver, conn, filepath):
    """
    return the args for the command
    :param data: Data.
    :param manager: Manager.
    :param server: Server.
    :param driver: Driver.
    :param conn: Connection.
    :param filepath: File.
    :return: args list.
    """
    args = []

    if 'list' in data:
        args.append('--list')
    else:
        host = server.host
        port = manager.local_bind_port if manager.use_ssh_tunnel \
            else server.port

        if host:
            args.extend(['--host', host])
        if port:
            args.extend(['--port', str(port)])
        # Connect as the user's own role, not the owner's.
        if manager.user:
            args.extend(['--username', manager.user])

        args.append('--no-password')

        set_value('role', '--role', data, args)
        # Never pass the user-supplied database name directly: see
        # database_conninfo() for why it is wrapped in a connection string.
        args.extend(['--dbname', utility_conninfo(
            data['database'], utility_connection_params(manager, server))])

        if data['format'] == 'directory':
            args.extend(['--format=d'])
        set_value('no_of_jobs', '--jobs', data, args)

        # Sections
        set_param('pre_data', '--section=pre-data', data, args)
        set_param('data', '--section=data', data, args)
        set_param('post_data', '--section=post-data', data, args)

        # Do not Save
        if not set_param('only_data', '--data-only', data, args):
            set_param('dns_owner', '--no-owner', data, args)
            set_param('dns_privilege', '--no-privileges', data, args)
            set_param('dns_tablespace', '--no-tablespaces', data, args)
            if manager.version >= 110000:
                set_param('dns_comments', '--no-comments', data, args)
                set_param('dns_publications', '--no-publications', data, args)
                set_param('dns_subscriptions', '--no-subscriptions', data,
                          args)
                set_param('dns_security_labels', '--no-security-labels', data,
                          args)
            if manager.version >= 150000:
                set_param('dns_table_access_method',
                          '--no-table-access-method', data, args)

        # Query Options
        set_param('include_create_database', '--create', data, args)
        set_param('clean', '--clean', data, args)
        set_param('if_exists', '--if-exists', data, args)
        set_param('single_transaction', '--single-transaction', data, args)

        # Table options
        set_param('enable_row_security', '--enable-row-security', data, args)
        set_param('no_data_fail_table', '--no-data-for-failed-tables', data,
                  args)

        # Disable options
        if not set_param('only_schema', '--schema-only', data, args):
            set_param('disable_trigger', '--disable-triggers', data, args)

        # Misc Options
        set_param('verbose', '--verbose', data, args)
        set_param('use_set_session_auth', '--use-set-session-authorization',
                  data, args)
        set_param('exit_on_error', '--exit-on-error', data, args)
        set_value('exclude_schema', '--exclude-schema', data, args)

        # PostgreSQL 18 and above options
        if manager.version >= 180000:
            # pg_restore refuses --statistics-only alongside --data-only or
            # --schema-only, and each --no-* option below alongside the
            # matching --*-only, so drop the narrower option rather than
            # letting the utility reject the whole command. The dialog
            # disables these switches, but a request can still arrive with
            # both set.
            if not data.get('only_data', None) and \
                    not data.get('only_schema', None):
                set_param('only_statistics', '--statistics-only', data, args)
            set_param('no_policies', '--no-policies', data, args)
            if not data.get('only_data', None):
                set_param('no_data', '--no-data', data, args)
            if not data.get('only_schema', None):
                set_param('no_schema', '--no-schema', data, args)
            if not data.get('only_statistics', None):
                set_param('no_statistics', '--no-statistics', data, args)

        set_multiple('schemas', '--schema', data, args, driver, conn, False)
        set_multiple('tables', '--table', data, args, driver, conn, False)
        set_multiple('functions', '--function', data, args, driver, conn,
                     False)
        set_multiple('triggers', '--trigger', data, args, driver, conn, False)
        set_multiple('trigger_funcs', '--function', data, args, driver, conn,
                     False)
        set_multiple('indexes', '--index', data, args, driver, conn, False)

    args.append(filepath)

    return args


def get_sql_util_args(data, manager, server, filepath):
    """
    return the args for the command
    :param data: Data.
    :param manager: Manager.
    :param server: Server.
    :param filepath: File.
    :return: args list.
    """
    restrict_key = secrets.token_hex(32)
    host = server.host
    port = manager.local_bind_port if manager.use_ssh_tunnel \
        else server.port
    # Never pass the user-supplied database name directly: see
    # database_conninfo() for why it is wrapped in a connection string.
    args = [
        '-c', f'\\restrict {restrict_key}',
        '--file', fs_short_path(filepath),
        '--dbname', utility_conninfo(
            data['database'], utility_connection_params(manager, server))
    ]
    if host:
        args.extend(['--host', host])

    if port:
        args.extend(['--port', str(port)])

    # Connect as the user's own role, not the owner's.
    if manager.user:
        args.extend(['--username', manager.user])

    return args


def use_restore_utility(data, manager, server, driver, conn, filepath):
    utility = manager.utility('restore')
    ret_val = does_utility_exist(utility)
    if ret_val:
        return ret_val, None, None

    args = get_restore_util_args(data, manager, server, driver, conn, filepath)

    return None, utility, args


def get_psql_version(utility):
    """
    Return the (major, minor) version of the given psql binary, with minor
    None for a development, beta or release candidate build, or None if
    the version cannot be determined.
    """
    try:
        out = subprocess.run([utility, '--version'], shell=False,
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None

    match = re.match(r'psql \([^)]*\) (\d+)(?:\.(\d+))?', out.stdout)
    if out.returncode != 0 or match is None:
        return None

    return int(match.group(1)), \
        int(match.group(2)) if match.group(2) is not None else None


def is_psql_safe_for_plain_restore(version):
    """
    Return True if a psql of the given (major, minor) version cannot be made
    to run a shell command by the plain-format file it restores.
    """
    if version is None:
        return False

    major, minor = version
    # A development, beta or release candidate build reports no minor
    # number, and is never presumed fixed, whatever its major version.
    if minor is None:
        return False
    if major > max(PSQL_UNRESTRICT_FIXED_MINOR):
        return True

    fixed_minor = PSQL_UNRESTRICT_FIXED_MINOR.get(major)
    return fixed_minor is not None and minor >= fixed_minor


def use_sql_utility(data, manager, server, filepath):
    utility = manager.utility('sql')
    ret_val = does_utility_exist(utility)
    if ret_val:
        return ret_val, None, None

    # In server mode the restore must not hand the user a way to run
    # commands as the pgAdmin service account, which an affected psql does.
    if config.SERVER_MODE and \
            not is_psql_safe_for_plain_restore(get_psql_version(utility)):
        return _(
            "A plain-format file cannot be restored with the psql utility "
            "at '{0}', because that version of psql lets the file run "
            "operating system commands. Configure the binary path for this "
            "server to use psql from PostgreSQL 14.24, 15.19, 16.15, 17.11, "
            "18.6 or later."
        ).format(utility), None, None

    args = get_sql_util_args(data, manager, server, filepath)

    return None, utility, args


def _open_and_inspect(data, filepath, manager):
    """Open the backup file and read its format and database name.

    Returns (error response or None, (format, dbname), utility file path,
    descriptor or None). On success the caller must close the descriptor;
    on error it is already closed.
    """
    utility = manager.utility('restore')
    ret_val = does_utility_exist(utility)
    if ret_val:
        return make_json_response(success=0, errormsg=ret_val), \
            None, None, None

    utility_file, fd, error = open_utility_file_or_error(
        filepath, for_write=False, is_directory=os.path.isdir(filepath))
    if error:
        return error, None, None, None

    try:
        info = inspect_archive(
            utility, utility_file,
            pass_fds=(fd,) if fd is not None else ())
    except BaseException as e:
        if fd is not None:
            os.close(fd)
        if not isinstance(e, (ArchiveInspectionError, OSError)):
            raise
        if isinstance(e, OSError):
            message = _("The restore utility could not be run.")
        else:
            # pg_restore's message names the file it was given; show the
            # user's own relative name instead of the storage path.
            message = str(e)
            for absolute in {filepath, utility_file}:
                message = message.replace(absolute, data['file'])
            message = message or _("The backup file could not be read.")
        return make_json_response(success=0, errormsg=message), \
            None, None, None
    return None, info, utility_file, fd


def _tree_connection_pid(manager, database):
    """Backend pid of pgAdmin's open Object Explorer connection to the
    database, or None. Looked up without registering a new connection."""
    tree = manager.connections.get(DB_STRING.format(database))
    if tree is None or not tree.connected():
        return None
    status, pid = tree.execute_scalar('SELECT pg_catalog.pg_backend_pid()')
    return pid if status else None


def _validate_new_database_job(data, filepath, server, manager, conn,
                               driver):
    """Phase 1 of restoring into a new database: every check that can
    fail, with no side effects.

    Returns (error response, None) or (None, plan), where plan is a dict:
        path: PATH_CREATE or PATH_PRECREATE, from the file's own contents
        data: the request data with adjust_options() applied and 'format'
            set from the file
        utility: the utility to launch
        args: its argument list, naming filepath
        utility_file: the file path to give the utility at launch
        fd: the open descriptor behind utility_file, or None; the caller
            must close it
        drop_oid: oid of the existing database to drop, or None
        exclude_pid: backend pid of the Object Explorer connection to the
            target, or None
    """
    error, info, utility_file, fd = _open_and_inspect(
        data, filepath, manager)
    if error:
        return error, None

    handed_on = False
    try:
        fmt, archive_dbname, archive_format = info
        target = data['database']
        path = choose_path(fmt, archive_dbname, target)
        adjusted = adjust_options(data, path, manager.db)
        if fmt == PLAIN:
            check_plain_file(utility_file, fd)
            adjusted['format'] = 'plain'
            error_msg, utility, args = use_sql_utility(
                adjusted, manager, server, filepath)
        else:
            check_options(adjusted, archive_format, manager.version)
            adjusted['format'] = 'directory' if os.path.isdir(filepath) \
                else 'custom'
            error_msg, utility, args = use_restore_utility(
                adjusted, manager, server, driver, conn, filepath)
        if error_msg is not None:
            return make_json_response(success=0, errormsg=error_msg), None

        exclude_pid = _tree_connection_pid(manager, target)
        drop_oid = validate_target(
            conn, target, manager.db,
            data.get('replace') is True, data.get('confirmed_oid'),
            exclude_pid)
        check_create_privilege(conn, target)
        if path == PATH_CREATE and not data.get('role'):
            # pg_restore logs in without the server's Role setting.
            check_create_privilege(conn, target, 'session_user')
        if fmt != PLAIN:
            check_restore_role(conn, target, data.get('role'), path,
                               manager.version)
        if path == PATH_PRECREATE and (fmt == PLAIN or not data.get('role')):
            # pgAdmin then creates it owned by current_user.
            check_login_inherits_owner(conn, target)
        handed_on = True
        return None, dict(
            path=path, data=adjusted, utility=utility, args=args,
            utility_file=utility_file, fd=fd, drop_oid=drop_oid,
            exclude_pid=exclude_pid)
    except Refusal as e:
        return make_json_response(
            status=e.status, success=0, errormsg=e.message,
            data={'reason': e.reason, **e.extra}), None
    except CatalogQueryError as e:
        return internal_server_error(errormsg=str(e)), None
    finally:
        if fd is not None and not handed_on:
            os.close(fd)


def _start_restore(server, manager, data, utility, args, utility_file, fd,
                   database):
    """Start the restore in the background and return its BatchProcess.
    The caller closes fd."""
    # The file is the value of psql's --file option, or pg_restore's final
    # positional argument.
    launch_args = list(args)
    if fd is not None:
        idx = args.index('--file') + 1 \
            if data['format'] == 'plain' else len(args) - 1
        launch_args[idx] = utility_file

    p = BatchProcess(
        desc=RestoreMessage(
            server.id,
            data['file'].encode('utf-8') if hasattr(
                data['file'], 'encode'
            ) else data['file'],
            *args,
            database=database
        ),
        cmd=utility, args=args, manager_obj=manager
    )
    p.set_env_variables(server)
    p.start(args=launch_args,
            pass_fds=(fd,) if fd is not None else ())
    return p


def _job_response(p):
    return make_json_response(
        data={'job_id': p.id, 'desc': p.desc.message, 'Success': 1}
    )


def _new_database_job(data, filepath, server, manager, conn, driver):
    """Restore into a new database: validate, then act."""
    error, plan = _validate_new_database_job(
        data, filepath, server, manager, conn, driver)
    if error:
        return error

    adjusted = plan['data']
    target = adjusted['target_database']
    dropped = False
    try:
        if plan['drop_oid'] is not None:
            drop_target(conn, manager, plan['drop_oid'], target)
            dropped = True
        if plan['path'] == PATH_PRECREATE:
            # psql runs without --role.
            owner = adjusted.get('role') \
                if adjusted['format'] != 'plain' else None
            create_target(conn, manager, target, owner or None)
        p = _start_restore(
            server, manager, adjusted, plan['utility'], plan['args'],
            plan['utility_file'], plan['fd'], target)
    except Refusal as e:
        return make_json_response(
            status=e.status, success=0, errormsg=e.message,
            data={'reason': e.reason, **e.extra})
    except Exception as e:
        current_app.logger.exception(e)
        message = str(e)
        if dropped:
            message = _('The original database "%s" has been dropped.') \
                % target + ' ' + message
        return make_json_response(status=410, success=0, errormsg=message)
    finally:
        if plan['fd'] is not None:
            os.close(plan['fd'])
    return _job_response(p)


@blueprint.route('/job/<int:sid>', methods=['POST'], endpoint='create_job')
@permissions_required(AllPermissionTypes.tools_restore)
@pga_login_required
def create_restore_job(sid):
    """
    Args:
        sid: Server ID

        Creates a new job for restore task

    Returns:
        None
    """
    is_error, errmsg, data, filepath = _get_create_req_data()
    if is_error:
        return errmsg

    # A target database is mandatory. Reject an empty/missing value up front:
    # otherwise the empty name would make libpq fall back to a database named
    # after the login role, silently restoring into the wrong database
    # instead of failing safely.
    if not data.get('database'):
        return bad_request(
            errormsg=_("Database parameter is required."))

    is_error, errmsg, driver, manager, conn, connected, server = \
        _connect_server(sid)
    if is_error:
        return errmsg

    if data.get('target_mode') == TARGET_MODE_NEW:
        return _new_database_job(
            data, filepath, server, manager, conn, driver)

    if data['format'] == 'plain':
        error_msg, utility, args = use_sql_utility(
            data, manager, server, filepath)
    else:
        error_msg, utility, args = use_restore_utility(
            data, manager, server, driver, conn, filepath)

    if error_msg is not None:
        return make_json_response(
            success=0,
            errormsg=error_msg
        )

    # In server mode, open the source ourselves without following a leaf
    # symbolic link and hand the utility /dev/fd/N, so it cannot be tricked
    # into reading elsewhere between the path check and its own open. A
    # directory (directory format) cannot be handed over that way; only the
    # directory itself is checked, and pg_restore opens the files inside it
    # by name, so a symbolic link planted inside it by someone who can write
    # to the storage directory is still followed.
    utility_file, fd, error = open_utility_file_or_error(
        filepath, for_write=False,
        is_directory=data['format'] == 'directory')
    if error:
        return error

    try:
        p = _start_restore(server, manager, data, utility, args,
                           utility_file, fd, data['database'])
    except Exception as e:
        current_app.logger.exception(e)
        return make_json_response(
            status=410,
            success=0,
            errormsg=str(e)
        )
    finally:
        if fd is not None:
            os.close(fd)
    return _job_response(p)


@blueprint.route(
    '/utility_exists/<int:sid>', endpoint='utility_exists'
)
@permissions_required(AllPermissionTypes.tools_restore)
@pga_login_required
def check_utility_exists(sid):
    """
    This function checks the utility file exist on the given path.

    Args:
        sid: Server ID
    Returns:
        None
    """
    # Fetch the server details like hostname, port, roles etc
    server = get_server(sid)

    if server is None:
        return make_json_response(
            success=0,
            errormsg=SERVER_NOT_FOUND
        )

    from pgadmin.utils.driver import get_driver
    driver = get_driver(PG_DEFAULT_DRIVER)
    manager = driver.connection_manager(server.id)

    utility = manager.utility('restore')
    ret_val = does_utility_exist(utility)
    if ret_val:
        return make_json_response(
            success=0,
            errormsg=ret_val
        )

    return make_json_response(success=1)


@blueprint.route(
    '/archive_info/<int:sid>', methods=['POST'], endpoint='archive_info'
)
@permissions_required(AllPermissionTypes.tools_restore)
@pga_login_required
def archive_info(sid):
    """Report whether a file is an archive or plain SQL, and its dbname."""
    is_error, errmsg, data, filepath = _get_create_req_data()
    if is_error:
        return errmsg

    is_error, errmsg, driver, manager, conn, connected, server = \
        _connect_server(sid)
    if is_error:
        return errmsg

    error, info, utility_file, fd = _open_and_inspect(
        data, filepath, manager)
    if error:
        return error
    if fd is not None:
        os.close(fd)

    return make_json_response(data={'format': info[0], 'dbname': info[1]})
