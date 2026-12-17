##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A blueprint module implementing the import and export functionality"""

import json
import copy
import os
import re

import config
from flask import Response, render_template, request, current_app
from flask_babel import gettext as _
from flask_security import current_user, permissions_required
from pgadmin.user_login_check import pga_login_required
from pgadmin.misc.bgprocess.processes import BatchProcess, IProcessDesc
from pgadmin.utils import PgAdminModule, get_storage_directory, IS_WIN, \
    does_utility_exist, get_server, filename_with_file_manager_path, \
    utility_conninfo, utility_connection_params, open_utility_file_or_error
from pgadmin.utils.ajax import make_json_response, bad_request, unauthorized

from config import PG_DEFAULT_DRIVER
from pgadmin.model import Server
from pgadmin.utils.server_access import get_server
from pgadmin.utils.constants import SERVER_NOT_FOUND
from pgadmin.settings import get_setting, store_setting
from pgadmin.tools.user_management.PgAdminPermissions import AllPermissionTypes

MODULE_NAME = 'import_export'
NOT_NULL_COLUMNS = 'not_null_columns'
NULL_COLUMNS = 'null_columns'


class ImportExportModule(PgAdminModule):
    """
    class ImportExportModule(PgAdminModule)

        A module class for import which is derived from PgAdminModule.
    """

    LABEL = _('Import/Export')

    def get_exposed_url_endpoints(self):
        """
        Returns:
            list: URL endpoints for backup module
        """
        return ['import_export.create_job', 'import_export.utility_exists',
                'import_export.get_settings']


blueprint = ImportExportModule(MODULE_NAME, __name__)


class IEMessage(IProcessDesc):
    """
    IEMessage(IProcessDesc)

    Defines the message shown for the import/export operation.
    """

    def __init__(self, *_args, **io_params):
        self.sid = io_params['sid']
        self.schema = io_params['schema']
        self.table = io_params['table']
        self.database = io_params['database']
        self._cmd = ''
        self.is_import = io_params['is_import']
        self.bfile = io_params['filename']

        if io_params['storage']:
            io_params['storage'] = io_params['storage'].replace('\\', '/')

        def cmd_arg(x):
            if x:
                x = x.replace('\\', '\\\\')
                x = x.replace('"', '\\"')
                x = x.replace('""', '\\"')

                return ' "' + x + '"'
            return ''

        def file_arg(x):
            x = cmd_arg(x)
            if io_params['storage'] is not None:
                x = x.replace(io_params['storage'], '<STORAGE_DIR>')
            return x

        replace_next = False
        output_next = False
        for arg in _args:
            if arg and len(arg) >= 2 and arg.startswith('--'):
                if arg == '--command':
                    replace_next = True
                output_next = arg == '--output'
                self._cmd += ' ' + arg
            elif output_next:
                self._cmd += file_arg(arg)
                output_next = False
            elif replace_next:
                arg = file_arg(arg)
                self._cmd += ' "' + arg + '"'
            else:
                self._cmd += cmd_arg(arg)

        # The data is fed to psql's standard input; show it as a shell would.
        if io_params.get('stdin_file'):
            self._cmd += ' <' + file_arg(io_params['stdin_file'])

    def get_server_name(self):
        # Fetch the server details like hostname, port, roles etc
        s = get_server(self.sid)

        if s is None:
            return _("Not available")
        host_port_str = ''
        if s.host:
            host_port_str = '({0}:{1})'.format(
                s.host, s.port) if s.port else '{0}'.format(s.host)

        return "{0} {1}".format(s.name, host_port_str)

    @property
    def message(self):
        # Fetch the server details like hostname, port, roles etc
        if self.schema is None and self.table is None:
            return _(
                "Copying table data using query on database '{0}' "
                "and server '{1}'"
            ).format(self.database, self.get_server_name())
        else:
            return _(
                "Copying table data '{0}.{1}' on database '{2}' "
                "and server '{3}'"
            ).format(
                self.schema, self.table, self.database,
                self.get_server_name()
            )

    @property
    def type_desc(self):
        if self.schema is None and self.table is None:
            return _("Export - Copying table data using query")
        else:
            _type_desc = _("Import - ") if self.is_import else _("Export - ")
            return _type_desc + _("Copying table data")

    def details(self, cmd, args):
        # Fetch the server details like hostname, port, roles etc
        if self.schema is None and self.table is None:
            object_str = "{0}".format(self.database)
        else:
            object_str = "{0}/{1}.{2}".format(self.database, self.schema,
                                              self.table)
        return {
            "message": self.message,
            "cmd": self._cmd,
            "server": self.get_server_name(),
            "object": object_str,
            "type": _("Import Data") if self.is_import else _("Export Data")
        }


@blueprint.route("/")
@pga_login_required
def index():
    return bad_request(errormsg=_("This URL cannot be called directly."))


def columns_to_string(columns, driver, conn):
    """
    This function create the columns list as a string
    """
    cols = None
    for col in columns:
        if cols:
            cols += ', '
        else:
            cols = '('
        cols += driver.qtIdent(conn, col)
    cols += ')'

    return cols


def _get_force_quote_column_list(data, driver, conn):
    """
    Get list of required columns for import/export.
    :param data: Data.
    :param key: Key.
    :param driver: PG Driver.
    :param conn: Connection.
    :return: return required column list.
    """
    cols = None

    if 'force_quote_columns' not in data:
        return cols

    # if export is using query then we need to check * is available in the
    # force_quote_columns then return *.
    if ('is_query_export' in data and data['is_query_export'] and
            '*' in data['force_quote_columns']):
        cols = '*'
    # If total columns is equal to selected columns for force quote then
    # return '*'
    elif ('total_columns' in data and
          len(data['force_quote_columns']) == data['total_columns']):
        cols = '*'
    else:
        if len(data['force_quote_columns']) > 0:
            cols = columns_to_string(data['force_quote_columns'], driver, conn)

    return cols


def _get_formatted_column_list(data, key, driver, conn):
    """
    Get list of required columns for import/export.
    :param data: Data.
    :param key: Key.
    :param driver: PG Driver.
    :param conn: Connection.
    :return: return required column list.
    """
    cols = None
    if key not in data:
        return cols

    # if server version is >= 17 and key is either NULL_COLUMNS or
    # NOT_NULL_COLUMNS and total columns is equal to selected columns then
    # return '*'
    if ('total_columns' in data and conn.manager.version >= 170000 and
        key in [NULL_COLUMNS, NOT_NULL_COLUMNS] and
            len(data[key]) == data['total_columns']):
        cols = '*'
    else:
        columns = data[key]
        if len(columns) > 0:
            cols = columns_to_string(columns, driver, conn)

    return cols


def _save_import_export_settings(settings):
    settings = {key: settings[key] for key in settings if key not in
                ['columns', 'database', 'schema', 'table', 'save_btn_icon',
                 'not_null_columns', 'null_columns', 'force_quote_columns',
                 'total_columns', 'is_query_export']}

    if settings['is_import']:
        settings['import_file_name'] = settings['filename']
    else:
        settings['export_file_name'] = settings['filename']

    # Get existing setting -
    old_settings = get_setting('import_export_setting')
    if old_settings and old_settings != 'null':
        old_settings = json.loads(old_settings)
        old_settings.update(settings)
        settings = json.dumps(settings)
    else:
        if 'import_file_name' not in settings:
            settings['import_file_name'] = ''
        elif 'export_file_name' not in settings:
            settings['export_file_name'] = ''
        settings = json.dumps(settings)

    store_setting('import_export_setting', settings)


# Whitelisted values for fields raw-interpolated into the \copy
# template. Defined at module level to avoid rebuilding per request.
_VALID_FORMATS = frozenset({'csv', 'text', 'binary', 'json'})
_VALID_ON_ERROR = frozenset({'stop', 'ignore', 'set_null'})
_VALID_LOG_VERBOSITY = frozenset({'default', 'verbose', 'silent'})
# The first server version accepting each of these values. They are
# checked only where cmd.sql would use them, so a value saved from an
# earlier import does not make an export, say, fail.
_MIN_VERSION_ON_ERROR = {'set_null': 190000}
_MIN_VERSION_LOG_VERBOSITY = {'silent': 180000}
# REJECT_LIMIT takes a positive bigint.
_MAX_REJECT_LIMIT = 9223372036854775807
# HEADER takes a non-negative integer (an int32) on PostgreSQL 19 and
# above; header_lines is only sent with the Header switch on, so 0 is
# not accepted.
_MAX_HEADER_LINES = 2147483647


def _copy_filename_literal(filename):
    """The file name as psql's \\copy expects it: wrapped in single quotes
    with only an embedded single quote doubled.

    psql parses the file name of \\copy itself, and that token has no
    backslash escapes and no E'...' form. qtLiteral() must not be used for
    it: for a value containing a backslash it returns an escape-string
    literal, which psql reads as a file named "E" followed by text it
    passes on to the server.
    """
    return "'" + filename.replace("'", "''") + "'"


def _identifier_strings(value):
    """The identifier strings columns_to_string() would feed to qtIdent()
    for value, whatever JSON type it arrives as. A list yields its string
    items and a dict its string keys (both are iterated by name), and a
    bare string yields itself: columns_to_string() iterates a string
    character by character, so a backslash anywhere in it still reaches
    qtIdent().
    """
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [n for n in value if isinstance(n, str)]
    if isinstance(value, dict):
        return [k for k in value if isinstance(k, str)]
    return []


def _identifier_has_unsafe_char(data):
    """Whether any schema, table or column name in data contains a
    backslash or a null byte.

    These names are wrapped with qtIdent() and interpolated into psql's
    \\copy command. qtIdent() doubles an embedded double quote but leaves
    a backslash untouched, while psql's \\copy parser (strtokx) treats a
    backslash inside a double-quoted identifier as an escape. A name
    containing a backslash can therefore end the quoted identifier early
    and break out of the command (CWE-78), the same class as the query
    guarded by _is_query_parens_balanced(). A null byte can truncate the
    C string so Python's validation and psql's parse disagree. pgAdmin
    never needs to name an object containing either, so such a name is
    rejected outright, as the query path does. The column lists reach the
    \\copy command's FORCE_* options even for a query export, so they are
    checked too.
    """
    names = _identifier_strings(data.get('schema')) + \
        _identifier_strings(data.get('table'))
    for key in ('columns', NOT_NULL_COLUMNS, NULL_COLUMNS,
                'force_quote_columns'):
        names += _identifier_strings(data.get(key))
    return any('\\' in n or '\x00' in n for n in names)


def _open_stdin_file(path):
    """Open the file an import reads, to become psql's standard input.
    The open does not block, so a FIFO cannot hang the request."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        os.set_blocking(fd, True)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _has_non_ascii_text(data):
    """Whether the query, or any schema, table or column name, in data
    contains a character outside ASCII. The file name is checked
    separately by _has_unsafe_non_ascii_filename(), since how much of it
    is safe to allow depends on who could have supplied it.

    psql's \\copy parser (strtokx) steps through a quoted token by the
    length of each character in the client encoding, and the server decides
    that encoding (a role or database default, PGOPTIONS, an event trigger,
    or a server that simply reports one). Under EUC_JP, SJIS, GBK, BIG5 and
    the like, a byte of a UTF-8 character can swallow the closing quote that
    follows it, so psql splits the command differently from the checks made
    here and can be led to TO/FROM PROGRAM (CWE-78). No multibyte encoding
    uses an ASCII byte to start a character, so ASCII text is split the same
    way in all of them. Only Windows still builds a \\copy command; see
    create_import_export_job().

    A hostile server can supply the schema, table and column names (by
    hosting a database the user chooses to export from), so those are
    refused in every mode. The query is the user's own text, not the
    server's, but is still refused for consistency and defence in depth.
    """
    query = data.get('query')
    texts = [query] if isinstance(query, str) else []
    texts += _identifier_strings(data.get('schema')) + \
        _identifier_strings(data.get('table'))
    for key in ('columns', NOT_NULL_COLUMNS, NULL_COLUMNS,
                'force_quote_columns'):
        texts += _identifier_strings(data.get(key))
    return any(not t.isascii() for t in texts)


# At most 3 bytes can follow the lead byte of a UTF-8 character, matching
# the longest multibyte sequence PQmblen() can swallow under the client
# encodings this guards against (see _has_non_ascii_text()).
_NON_ASCII_NEAR_QUOTE_RE = re.compile(r"[^\x00-\x7f][\x00-\x7f]{0,2}(?:'|$)")


def _has_unsafe_non_ascii_filename(filename):
    """Whether filename could lead psql's \\copy parser to swallow its
    closing quote under a hostile client encoding (see
    _has_non_ascii_text()).

    In server mode the file path is built from the user's own storage
    directory or a server-supplied name, which a hostile server could
    shape, so any non-ASCII byte anywhere in it is refused outright.

    In desktop mode the path is the user's own choice on their own
    machine, not something a hostile server can plant, so only a
    non-ASCII byte close enough to a closing quote to swallow it is
    refused -- this avoids needlessly blocking an otherwise safe,
    everyday non-ASCII folder name, such as one holding the user's own
    name.
    """
    if not isinstance(filename, str) or filename.isascii():
        return False
    if config.SERVER_MODE:
        return True
    return bool(_NON_ASCII_NEAR_QUOTE_RE.search(filename))


def _is_query_parens_balanced(query):
    """
    Check that parentheses are balanced in the query, matching the
    behavior of psql's \\copy (...) parser (strtokx in
    parse_slash_copy). Returns False if depth goes negative, which
    would allow breaking out of the \\copy (...) context.

    IMPORTANT: This parser must be at least as restrictive as psql's
    strtokx in parse_slash_copy. psql only recognizes:
      - Single-quoted strings ('...' with '' and \\' escaping)
      - Double-quoted identifiers ("..." with "" escaping)
      - Parentheses as nesting delimiters
    It does NOT recognize --, /* */, or $tag$...$tag$. We must not
    skip content inside those constructs either, or an attacker can
    hide an unbalanced ) inside them to bypass validation.

    Backslash handling inside a quoted token is ambiguous: psql
    treats \\ as a plain character when
    standard_conforming_strings=on (the default since PG 9.1, and
    the default on every PostgreSQL version pgAdmin 4 supports), but
    as an escape character when scs=off or inside E'...' strings.
    strtokx takes that escape character from the connection's scs
    setting and applies it to whichever quote opened the token, so
    the ambiguity affects double-quoted identifiers exactly as it
    affects single-quoted strings.

    Silently picking one interpretation can let a crafted query be
    accepted here while psql parses it differently, in either
    direction: a \\' that we treat as "still inside the string"
    while psql, under the default scs=on, treats as the string's
    closing quote, or a \\" that we treat as closing an identifier
    while psql, under scs=off, treats as an escaped quote. Either
    desynchronises our quote state from psql's and leaves a real ')'
    exposed to close the wrapping \\copy (...) context. Rather than
    guess the server's scs setting, we reject any query containing a
    backslash inside a quoted token outright.
    """
    depth = 0
    i = 0
    length = len(query)

    while i < length:
        ch = query[i]

        # Single-quoted string literal: skip to closing quote.
        # Handles the '' escape sequence to match psql's strtokx.
        # A bare backslash is rejected outright (see docstring):
        # its meaning depends on standard_conforming_strings, which
        # we cannot reliably know here, so we refuse to guess.
        if ch == "'":
            i += 1
            while i < length:
                if query[i] == '\\':
                    return False  # ambiguous escape: reject
                elif query[i] == "'":
                    if i + 1 < length and query[i + 1] == "'":
                        i += 2  # '' escape
                    else:
                        break
                else:
                    i += 1
            if i >= length:
                return False  # Unterminated string literal
            i += 1
            continue

        # Double-quoted identifier: skip to closing quote.
        # Handles the "" escape sequence to match psql's strtokx.
        # A bare backslash is rejected outright for the same reason
        # as in a single-quoted string (see docstring): strtokx
        # applies its escape character to whichever quote opened the
        # token, so under standard_conforming_strings=off a \" is an
        # escaped quote to psql but a closing quote to us.
        if ch == '"':
            i += 1
            while i < length:
                if query[i] == '\\':
                    return False  # ambiguous escape: reject
                elif query[i] == '"':
                    if i + 1 < length and query[i + 1] == '"':
                        i += 2  # escaped quote
                    else:
                        break
                else:
                    i += 1
            if i >= length:
                return False  # Unterminated identifier
            i += 1
            continue

        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth < 0:
                return False

        i += 1

    return depth >= 0


_DOLLAR_TAG_RE = re.compile(r'\$(?:[^\W\d]\w*)?\$')


def _strip_trailing_semicolons(query):
    """Strip trailing SQL statement semicolons and whitespace after them.

    pgAdmin wraps a query export inside COPY (...) TO STDOUT (or \\copy
    (...) on Windows), where PostgreSQL rejects a trailing semicolon
    inside the parentheses. Scan forward past quoted literals/identifiers
    and SQL comments so semicolons inside comments (e.g. ``-- c;\\n``)
    or strings are not mistaken for statement terminators, and trailing
    newlines terminating ``--`` comments are preserved.
    """
    n = len(query)
    i = 0
    trailing_semi_start = None

    while i < n:
        ch = query[i]

        # Single-quoted string literal ('...' with '' escaping)
        if ch == "'":
            trailing_semi_start = None
            i += 1
            while i < n:
                if query[i] == "'":
                    if i + 1 < n and query[i + 1] == "'":
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    i += 1
            continue

        # Double-quoted identifier ("..." with "" escaping)
        if ch == '"':
            trailing_semi_start = None
            i += 1
            while i < n:
                if query[i] == '"':
                    if i + 1 < n and query[i + 1] == '"':
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    i += 1
            continue

        # Dollar-quoted string ($tag$...$tag$)
        if ch == '$':
            m = _DOLLAR_TAG_RE.match(query, i)
            if m:
                trailing_semi_start = None
                tag = m.group(0)
                close_pos = query.find(tag, m.end())
                if close_pos == -1:
                    i = n
                else:
                    i = close_pos + len(tag)
                continue

        # Line comment (-- ... up to newline; leave newline intact)
        if ch == '-' and i + 1 < n and query[i + 1] == '-':
            trailing_semi_start = None
            i += 2
            while i < n and query[i] not in ('\n', '\r'):
                i += 1
            continue

        # Nested block comment (/* ... */)
        if ch == '/' and i + 1 < n and query[i + 1] == '*':
            trailing_semi_start = None
            depth = 1
            i += 2
            while i < n and depth > 0:
                if query[i:i + 2] == '/*':
                    depth += 1
                    i += 2
                elif query[i:i + 2] == '*/':
                    depth -= 1
                    i += 2
                else:
                    i += 1
            continue

        if ch == ';':
            if trailing_semi_start is None:
                trailing_semi_start = i
        elif not ch.isspace():
            trailing_semi_start = None

        i += 1

    if trailing_semi_start is not None:
        return query[:trailing_semi_start]
    return query


def update_data_for_import_export(data):
    """
    This function will update the data. Remove unwanted keys based on
    import/export type
    """
    keys_not_required_with_query = ['on_error', 'log_verbosity',
                                    'reject_limit', 'freeze',
                                    'default_string', 'header_lines']
    if data.get('is_query_export') is True:
        for k in keys_not_required_with_query:
            data.pop(k, None)
        data['is_import'] = False
    else:
        data.pop('query', None)


@blueprint.route('/job/<int:sid>', methods=['POST'], endpoint="create_job")
@permissions_required(AllPermissionTypes.tools_import_export_data)
@pga_login_required
def create_import_export_job(sid):
    """
    Args:
        sid: Server ID

        Creates a new job for import and export table data functionality

    Returns:
        None
    """
    if request.form:
        data = json.loads(request.form['data'])
    else:
        data = json.loads(request.data)

    # A target database is mandatory. Reject an empty/missing value up front:
    # otherwise the empty name would make libpq fall back to a database named
    # after the login role, silently copying data to or from the wrong
    # database instead of failing safely.
    if not data.get('database'):
        return bad_request(
            errormsg=_("Database parameter is required."))

    # Fetch the server details like hostname, port, roles etc
    server = get_server(sid)

    if server is None:
        return bad_request(errormsg=_("Could not find the specified server."))

    # To fetch MetaData for the server
    from pgadmin.utils.driver import get_driver
    driver = get_driver(PG_DEFAULT_DRIVER)
    manager = driver.connection_manager(server.id)
    conn = manager.connection()
    connected = conn.connected()

    if not connected:
        return bad_request(errormsg=_("Please connect to the server first..."))

    # Get the utility path from the connection manager
    utility = manager.utility('sql')
    ret_val = does_utility_exist(utility)
    if ret_val:
        return make_json_response(
            success=0,
            errormsg=ret_val
        )
    # Copy request data to store
    new_settings = copy.deepcopy(data)

    # Get the storage path from preference
    storage_dir = get_storage_directory()

    if 'filename' in data:
        try:
            _file = filename_with_file_manager_path(
                data['filename'], not data['is_import'])
        except PermissionError as e:
            return unauthorized(errormsg=e.strerror or str(e))
        except Exception as e:
            # str(e) would leak the user's absolute storage path; strerror is
            # the reason without it, matching open_utility_file_or_error().
            return bad_request(
                errormsg=getattr(e, 'strerror', None) or str(e))

        if not _file:
            return bad_request(errormsg=_('Please specify a valid file.'))
        elif IS_WIN:
            _file = _file.replace('\\', '/')

        data['filename'] = _file
    else:
        return bad_request(errormsg=_('Please specify a valid file.'))

    # Validate fields that are interpolated raw into the \copy template
    # to prevent metacommand injection via these parameters. Normalize
    # to lowercase so downstream template equality checks
    # (e.g. data.format == 'csv') match regardless of input case.
    fmt = data.get('format', '')
    if not isinstance(fmt, str):
        return bad_request(errormsg=_('Format must be a string.'))
    if fmt.lower() not in _VALID_FORMATS:
        return bad_request(errormsg=_('Invalid format specified.'))
    data['format'] = fmt.lower()

    # ON_ERROR and LOG_VERBOSITY are only used on PostgreSQL 17 and above,
    # by a COPY FROM in text or csv format, and LOG_VERBOSITY only with
    # ON_ERROR ignore or set_null.
    uses_on_error = manager.version >= 170000 and \
        bool(data.get('is_import')) and \
        data.get('is_query_export') is not True and \
        data['format'] in ('csv', 'text')

    if data['format'] == 'json':
        if manager.version < 190000:
            return bad_request(
                errormsg=_(
                    'JSON format is only supported for PostgreSQL 19 '
                    'and above.'
                )
            )
        if data.get('is_import') and data.get('is_query_export') is not True:
            return bad_request(
                errormsg=_(
                    'JSON format is only supported for export operations.'
                )
            )

    if 'on_error' in data:
        val = data['on_error']
        if not isinstance(val, str):
            return bad_request(
                errormsg=_('on_error must be a string.')
            )
        if val.lower() not in _VALID_ON_ERROR:
            return bad_request(
                errormsg=_('Invalid on_error value.')
            )
        data['on_error'] = val.lower()
        if uses_on_error and manager.version < \
                _MIN_VERSION_ON_ERROR.get(data['on_error'], 0):
            return bad_request(
                errormsg=_('On Error {0} requires PostgreSQL {1} or '
                           'later.').format(
                    data['on_error'],
                    _MIN_VERSION_ON_ERROR[data['on_error']] // 10000)
            )

    if 'log_verbosity' in data:
        val = data['log_verbosity']
        if not isinstance(val, str):
            return bad_request(
                errormsg=_('log_verbosity must be a string.')
            )
        if val.lower() not in _VALID_LOG_VERBOSITY:
            return bad_request(
                errormsg=_('Invalid log_verbosity value.')
            )
        data['log_verbosity'] = val.lower()
        if uses_on_error and \
                data.get('on_error') in ('ignore', 'set_null') and \
                manager.version < \
                _MIN_VERSION_LOG_VERBOSITY.get(data['log_verbosity'], 0):
            return bad_request(
                errormsg=_('Log Verbosity {0} requires PostgreSQL {1} or '
                           'later.').format(
                    data['log_verbosity'],
                    _MIN_VERSION_LOG_VERBOSITY[data['log_verbosity']] //
                    10000)
            )

    # REJECT_LIMIT is interpolated raw as well, so accept only a positive
    # integer (sent as a number, or as a string of digits). An empty value
    # means no limit, so the option is left out.
    val = data.get('reject_limit')
    if val is None or val == '':
        data.pop('reject_limit', None)
    else:
        if isinstance(val, str) and val.isascii() and val.isdigit():
            # Bound the length before int(), which refuses very long
            # strings with a ValueError; leading zeros do not count.
            digits = val.lstrip('0') or '0'
            if len(digits) <= len(str(_MAX_REJECT_LIMIT)):
                val = int(digits)
        if isinstance(val, bool) or not isinstance(val, int) or \
                not 0 < val <= _MAX_REJECT_LIMIT:
            return bad_request(
                errormsg=_('Reject limit must be a positive integer.')
            )
        data['reject_limit'] = val

    # HEADER <integer> is interpolated raw too, so the number of header
    # lines to skip on import must be a positive integer. An empty value
    # means the default of one line, so plain HEADER is used.
    val = data.get('header_lines')
    if val is None or val == '':
        data.pop('header_lines', None)
    else:
        if isinstance(val, str) and val.isascii() and val.isdigit():
            digits = val.lstrip('0') or '0'
            if len(digits) <= len(str(_MAX_HEADER_LINES)):
                val = int(digits)
        if isinstance(val, bool) or not isinstance(val, int) or \
                not 0 < val <= _MAX_HEADER_LINES:
            return bad_request(
                errormsg=_('Header lines must be a positive integer.')
            )
        data['header_lines'] = val

    # A schema, table or column name is interpolated into psql's \copy
    # command via qtIdent(), which does not escape a backslash; reject one
    # outright to prevent breaking out of the command (CWE-78). See
    # _identifier_has_unsafe_char().
    if _identifier_has_unsafe_char(data):
        return bad_request(
            errormsg=_('A schema, table or column name must not contain a '
                       'backslash or null byte.'))

    # psql is sent a plain COPY ... TO STDOUT or FROM STDIN with --command,
    # which it passes to the server without parsing, and the data goes
    # through --output or psql's standard input. It used to be sent a \copy
    # command, which psql does parse, in a way that depends on the client
    # encoding the server chooses, so no check made here can be sure how it
    # would split a name or query containing non-ASCII text (see
    # _has_non_ascii_text()). On Windows, psql opens an --output file and
    # reads its standard input in text mode, which would corrupt the data,
    # so \copy is still used there, so the text must then be ASCII -- in
    # desktop mode too, since a malicious server could push the same
    # client-encoding trick to code execution on the user's own machine,
    # not only on a shared pgAdmin host.
    stdio = not IS_WIN
    if not stdio:
        if _has_non_ascii_text(data):
            return bad_request(
                errormsg=_('On Windows, the query and the schema, table '
                           'and column names must contain only ASCII '
                           'characters.'))
        if _has_unsafe_non_ascii_filename(data.get('filename')):
            return bad_request(
                errormsg=_("On Windows, the file name must not end in a "
                           "non-ASCII character."))

    # Get required and other columns list
    cols = _get_formatted_column_list(data, 'columns', driver, conn)
    not_null_cols = _get_formatted_column_list(data, NOT_NULL_COLUMNS,
                                               driver, conn)
    null_cols = _get_formatted_column_list(data, NULL_COLUMNS, driver,
                                           conn)
    quote_cols = _get_force_quote_column_list(data, driver, conn)

    # Save the settings
    _save_import_export_settings(new_settings)

    # Remove unwanted keys from data
    update_data_for_import_export(data)

    # Validate the query when this is a query-based export. On Windows
    # the raw query is interpolated into psql's \copy (...) template, so
    # we must ensure it cannot break out of that context (CWE-78). The
    # checks are kept elsewhere too, as a second line of defence.
    if data.get('is_query_export') is True:
        query = data.get('query')
        if not isinstance(query, str) or not query.strip():
            return bad_request(
                errormsg=_('Query is required for query-based export.')
            )
        # Reject null bytes which could cause C-string truncation
        # mismatch between Python validation and psql execution.
        if '\x00' in query:
            return bad_request(
                errormsg=_('The query contains invalid characters.')
            )
        # Strip trailing semicolons (and any whitespace after them) so
        # queries ending with ';' work inside COPY (...), and re-check for
        # emptiness in case the input consisted solely of semicolons.
        query = _strip_trailing_semicolons(query)
        if not query.strip():
            return bad_request(
                errormsg=_('Query is required for query-based export.')
            )
        # Replace line breaks with space (required for Windows; also
        # prevents psql metacommand termination on \r or \n). A plain
        # COPY keeps them, so a -- comment ends where the user ended it.
        if not stdio:
            query = query.replace('\r\n', ' ') \
                .replace('\r', ' ').replace('\n', ' ')
        # Validate that parentheses are balanced. An unbalanced ')'
        # would close the \copy (...) context and allow injection of
        # arbitrary metacommand syntax (e.g. ") TO PROGRAM 'cmd'"
        # for RCE).
        if not _is_query_parens_balanced(query):
            return bad_request(
                errormsg=_('The query contains unbalanced parentheses.')
            )
        data['query'] = query

    # Create the COPY FROM/TO  from template
    temp_path = 'import_export/sql/#{0}#/cmd.sql'.format(manager.version)
    query = render_template(temp_path, conn=conn, data=data, columns=cols,
                            filename=_copy_filename_literal(
                                data['filename']),
                            stdio=stdio,
                            not_null_columns=not_null_cols,
                            null_columns=null_cols,
                            force_quote_columns=quote_cols)

    def output_args(filename):
        if not stdio or data['is_import']:
            return []
        # psql treats an --output name starting with '|' as a command to
        # pipe the output to, rather than a file to open, so a name
        # starting with it must not reach --output unchanged. This only
        # runs on POSIX (stdio), where filename_with_file_manager_path()
        # always returns an absolute path, so 'filename' here is always
        # absolute (or '/dev/fd/<N>' in Linux server mode) and starts
        # with '/' -- except in the tests, which pass a relative name.
        # The './' prefix below guards that case. Keep this true if
        # either function changes.
        if not os.path.isabs(filename):
            filename = os.path.join('.', filename)
        # --quiet keeps the command tag out of the file on older psql.
        return ['--quiet', '--output', filename]

    # Never pass the user-supplied database name directly: see
    # database_conninfo() for why it is wrapped in a connection string.
    conninfo = utility_conninfo(data['database'],
                                utility_connection_params(manager, server))
    args = ['--dbname', conninfo] + output_args(data['filename']) + \
        ['--command', query]

    # In server mode, open the file ourselves without following a leaf
    # symbolic link and hand psql /dev/fd/N, so it cannot be tricked into
    # using another file between the path check and its own open. The
    # stored arguments and description keep the real name.
    utility_file, fd, error = open_utility_file_or_error(
        data['filename'], for_write=not data['is_import'])
    if error:
        return error

    launch_args = args
    stdin_fd = None
    pass_fds = ()
    try:
        if stdio and data['is_import']:
            # The file becomes psql's standard input, read by COPY ...
            # FROM STDIN; no file name reaches psql at all.
            if fd is None:
                stdin_fd = _open_stdin_file(data['filename'])
            else:
                stdin_fd, fd = fd, None
        elif fd is not None:
            pass_fds = (fd,)
            if stdio:
                launch_args = ['--dbname', conninfo] + \
                    output_args(utility_file) + ['--command', query]
            else:
                launch_args = ['--dbname', conninfo, '--command',
                               render_template(
                                   temp_path, conn=conn,
                                   data=dict(data, filename=utility_file),
                                   filename=_copy_filename_literal(
                                       utility_file),
                                   stdio=stdio, columns=cols,
                                   not_null_columns=not_null_cols,
                                   null_columns=null_cols,
                                   force_quote_columns=quote_cols)]
    except Exception as e:
        for d in (fd, stdin_fd):
            if d is not None:
                os.close(d)
        if isinstance(e, OSError):
            # strerror only: the path would reveal the storage directory.
            return bad_request(errormsg=e.strerror or str(e))
        raise

    try:
        io_params = {
            'sid': sid,
            'schema': data['schema'] if 'schema' in data else None,
            'table': data['table'] if 'table' in data else None,
            'database': data['database'],
            'is_import': data['is_import'],
            'filename': data['filename'],
            'storage': storage_dir,
            'utility': utility,
            'stdin_file': data['filename'] if stdin_fd is not None else None
        }

        p = BatchProcess(
            desc=IEMessage(
                *args,
                **io_params
            ),
            cmd=utility, args=args, manager_obj=manager
        )

        env = dict()
        env['PGHOST'] = server.host
        env['PGPORT'] = \
            str(manager.local_bind_port) if manager.use_ssh_tunnel else str(
                server.port)
        # Connect as the user's own role, not the owner's.
        env['PGUSER'] = manager.user

        # Delete the empty keys
        for key, value in dict(env).items():
            if value is None:
                del env[key]

        p.set_env_variables(server, env=env)
        p.start(args=launch_args, pass_fds=pass_fds, stdin=stdin_fd)
        jid = p.id
    except Exception as e:
        current_app.logger.exception(e)
        return bad_request(errormsg=str(e))
    finally:
        for d in (fd, stdin_fd):
            if d is not None:
                os.close(d)

    # Return response
    return make_json_response(
        data={'job_id': jid, 'desc': p.desc.message, 'success': 1}
    )


@blueprint.route('/get_settings/', methods=['GET'], endpoint='get_settings')
@permissions_required(AllPermissionTypes.tools_import_export_data)
@pga_login_required
def get_import_export_settings():
    settings = get_setting('import_export_setting', None)
    if settings is None:
        return make_json_response(success=True, data={})
    else:
        data = json.loads(settings)
        return make_json_response(success=True, data=data)


@blueprint.route(
    '/utility_exists/<int:sid>', endpoint='utility_exists'
)
@permissions_required(AllPermissionTypes.tools_import_export_data)
@pga_login_required
def check_utility_exists(sid):
    """
    This function checks the utility file exist on the given path.

    Args:
        sid: Server ID
    Returns:
        None
    """

    server = get_server(sid)

    if server is None:
        return make_json_response(
            success=0,
            errormsg=SERVER_NOT_FOUND
        )

    from pgadmin.utils.driver import get_driver
    driver = get_driver(PG_DEFAULT_DRIVER)
    manager = driver.connection_manager(server.id)

    utility = manager.utility('sql')
    ret_val = does_utility_exist(utility)
    if ret_val:
        return make_json_response(
            success=0,
            errormsg=ret_val
        )

    return make_json_response(success=1)
