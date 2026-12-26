##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Implementation of Connection.
It is a wrapper around the actual psycopg3 driver, and connection
object.
"""

import copy
import os
import re
import secrets
import datetime
import asyncio
import json
from collections import deque
from math import isfinite, isnan
from weakref import ref
from xml.sax.saxutils import escape as xml_escape, quoteattr as xml_quoteattr
import psycopg
from flask import g, current_app
from flask_babel import gettext
from flask_security import current_user
from pgadmin.utils.crypto import decrypt, DECRYPT_ERRORS
from psycopg._encodings import py_codecs as encodings
from psycopg.pq import ExecStatus, TransactionStatus

import config
from pgadmin.model import User
from pgadmin.utils.exception import ConnectionLost, CryptKeyMissing
from pgadmin.utils import get_complete_file_path
from pgadmin.utils.ajax import internal_server_error
from ..abstract import BaseConnection
from .cursor import DictCursor, AsyncDictCursor, AsyncDictServerCursor, \
    RetainedResultCursor
from .typecast import register_binary_data_typecasters,\
    register_global_typecasters, register_string_typecasters,\
    register_binary_typecasters, register_array_to_string_typecasters,\
    register_numeric_typecasters, PSYCOPG_SUPPORTED_JSON_TYPES
from .encoding import get_encoding, configure_driver_encodings
from pgadmin.utils.text_sanitize import sanitize_external_text
from pgadmin.utils import csv_lib as csv
from pgadmin.utils.master_password import get_crypt_key
from io import StringIO
from pgadmin.utils.locker import ConnectionLocker
from pgadmin.utils.driver import get_driver
from pgadmin.utils.pg_oauth2 import OAuthSignInRequired, OAuthTokenError
from pgadmin.utils.token_auth import connection_credentials
from pgadmin.utils.auth_method import AUTH_METHOD_PASSWORD, \
    is_token_auth_method


# On Windows, Psycopg is not compatible with the default ProactorEventLoop.
# So, setting to SelectorEventLoop.
if os.name == 'nt':
    asyncio.set_event_loop_policy(
        asyncio.WindowsSelectorEventLoopPolicy()
    )

_ = gettext


def _settings_changed_message():
    """The error for a connection whose server settings changed while it
    was being opened."""
    return gettext(
        'The server settings changed while the connection was being '
        'opened; please connect again.')


def _json_default(value):
    """Fallback serialiser for values that json cannot encode natively
    (dates, Decimals, intervals, etc.)."""
    return str(value)


# XML 1.0 permits tab, newline, carriage return and nothing else below U+0020,
# and forbids the surrogate range and U+FFFE/U+FFFF. Those characters cannot
# even be written as character references, so a parser rejects the whole
# document: a text column legally holding chr(1) would otherwise produce a
# file nothing can open.
_XML_ILLEGAL_CHARS = re.compile(
    '[^\u0009\u000a\u000d\u0020-\ud7ff\ue000-\ufffd'
    '\U00010000-\U0010ffff]'
)

# Substituted for anything XML cannot carry.
_XML_REPLACEMENT = '\ufffd'


def _to_text(value):
    """Render a value as text for the structured output formats."""
    if isinstance(value, (memoryview, bytes, bytearray)):
        # Match the hex form PostgreSQL itself uses for bytea, rather than
        # letting str() produce something like '<memory at 0x7f...>'.
        return '\\x' + bytes(value).hex()
    if isinstance(value, float) and not isfinite(value):
        return 'NaN' if isnan(value) else \
            ('Infinity' if value > 0 else '-Infinity')
    return str(value)


def _xml_text(value):
    """Escape a value for XML, dropping characters XML cannot represent."""
    return xml_escape(
        _XML_ILLEGAL_CHARS.sub(_XML_REPLACEMENT, _to_text(value)))


def _xml_attr(value):
    """Quote an attribute value for XML, with the same sanitising."""
    return xml_quoteattr(_XML_ILLEGAL_CHARS.sub(_XML_REPLACEMENT, str(value)))


def _json_safe(value):
    """Convert a value into something json can encode, and validly.

    NaN and Infinity are not JSON tokens: json.dumps emits them bare by
    default, which Python itself will read back but most other parsers
    reject, so they become the strings PostgreSQL uses for them. bytea is
    rendered in the same hex form as elsewhere. Containers are walked
    because a float8[] or a json column can hold either case nested.
    """
    if isinstance(value, (memoryview, bytes, bytearray)):
        return _to_text(value)
    if isinstance(value, float) and not isfinite(value):
        return _to_text(value)
    if isinstance(value, dict):
        return {key: _json_safe(val) for key, val in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(val) for val in value]
    return value


def _generate_json(cur, records, results):
    """Stream the result set as a JSON array of row objects.

    The first batch of rows (``results``) has already been fetched by the
    caller; subsequent batches are pulled with ``fetchmany(records)``.

    The 'Replace null values with' preference is deliberately not applied:
    it exists because CSV has no way to distinguish an empty field from a
    NULL, whereas JSON has null, and substituting the placeholder string
    would turn every NULL into ordinary text.
    """
    # One chunk per fetched batch rather than per row, as the CSV path does,
    # so a large export is not streamed as a very long run of tiny pieces.
    separator = '['
    while results:
        batch = []
        for row in results:
            batch.append(separator)
            batch.append(json.dumps(
                {key: _json_safe(value) for key, value in dict(row).items()},
                default=_json_default, allow_nan=False))
            separator = ','
        yield ''.join(batch)
        results = cur.fetchmany(records)
    yield ']'


def _generate_xml(cur, records, results, header):
    """Stream the result set as XML.

    Column names are emitted as escaped ``name`` attributes (rather than
    element names) so that column names which are not valid XML element
    names are handled safely. As with JSON, NULLs are reported natively,
    via null="true", rather than through the CSV placeholder preference.
    """
    yield '<?xml version="1.0" encoding="UTF-8"?>\n<data_output>'
    while results:
        # As with JSON, one chunk per fetched batch rather than per row.
        batch = []
        for row in results:
            batch.append('<row>')
            for column in header:
                value = row.get(column)
                if value is None:
                    batch.append(
                        '<column name={0} null="true"/>'.format(
                            _xml_attr(column)))
                else:
                    batch.append('<column name={0}>{1}</column>'.format(
                        _xml_attr(column), _xml_text(value)))
            batch.append('</row>')
        yield ''.join(batch)
        results = cur.fetchmany(records)
    yield '</data_output>'


# The xml type's OID.
PG_XML_TYPE = 142


def _generate_single_value(data_format, value, type_code=None):
    """Render a genuine single-row, single-column result directly, per
    issue #3205: no array wrapper for JSON, no <row>/<column> wrapper for
    XML, just the value itself. NULL is reported the same way it is
    elsewhere: JSON null, or an empty element with null="true".

    A json or jsonb value saved as JSON, or an xml value saved as XML, is
    already a document in that format (the loaders hand them over as
    text), so it is written as it is rather than quoted or escaped.
    """
    if value is not None and (
            (data_format == 'json' and
             type_code in PSYCOPG_SUPPORTED_JSON_TYPES) or
            (data_format == 'xml' and type_code == PG_XML_TYPE)):
        return value

    if data_format == 'json':
        return json.dumps(
            _json_safe(value), default=_json_default, allow_nan=False)

    if value is None:
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<data_output null="true"/>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<data_output>{0}</data_output>'.format(_xml_text(value)))


# Register global type caster which will be applicable to all connections.
register_global_typecasters()
configure_driver_encodings(encodings)


# Statements that leave no result set behind for poll() to report on, and
# which therefore need the cursor they ran on to become the async cursor.
# ROLLBACK covers ROLLBACK TO SAVEPOINT as well, and START covers START
# TRANSACTION, there being no other START in the grammar.
TRANSACTION_CONTROL_KEYWORDS = frozenset({
    'abort', 'begin', 'commit', 'end', 'release', 'rollback', 'savepoint',
    'start'
})


# A leading identifier or keyword, as PostgreSQL's lexer reads one.
_LEADING_WORD = re.compile(r'[^\W\d][\w$]*')


def _skip_leading_comments(query):
    """
    Return the given statement with any leading whitespace and SQL comments
    removed. Both -- line comments and /* */ block comments are skipped,
    the latter nesting as they do in PostgreSQL.

    Args:
        query: SQL statement
    """
    pos = 0
    length = len(query)

    while pos < length:
        if query[pos].isspace():
            pos += 1
        elif query.startswith('--', pos):
            newline = query.find('\n', pos)
            pos = length if newline == -1 else newline + 1
        elif query.startswith('/*', pos):
            depth = 1
            pos += 2
            while pos < length and depth:
                if query.startswith('/*', pos):
                    depth += 1
                    pos += 2
                elif query.startswith('*/', pos):
                    depth -= 1
                    pos += 2
                else:
                    pos += 1
        else:
            break

    return query[pos:]


def _is_transaction_control(query):
    """
    Report whether the given statement is a transaction-control statement,
    judged by its leading keyword once any leading comments are skipped.

    Args:
        query: SQL statement, as passed to execute_void()
    """
    # Take the keyword as a whole word, so that a comment or semicolon
    # written straight after it (COMMIT/* note */; or COMMIT;-- note) does
    # not become part of it, whilst BEGINNING is still not BEGIN.
    match = _LEADING_WORD.match(_skip_leading_comments(query))

    return bool(match) and \
        match.group().lower() in TRANSACTION_CONTROL_KEYWORDS


class _Execution:
    """
    The results of a script run by the Query Tool, kept so that all of them
    can be shown.

    * execution_id - identifies the script. A request for a result gives it,
      so that it never reads the result of a later script instead.
    * summary - describes every result, see AsyncDictCursor.split_results().
    * results - the results with rows that were kept, by their index.
    * explain_results - the plans of the script's statements, if they were
      asked for and run by execute_explain().
    * explain_error - which of those statements failed.
    * editable_results - what is needed to save changes to a result, by its
      index, for those that can be edited.
    * saved_keys - the keys that saving changes gave to or took from the rows
      of a result, by its index. See EditableResultSet.
    * is_cancelled - True once cancelling the script was asked for.
    * is_current - False once a COMMIT or ROLLBACK from the toolbar has run,
      as poll() then reports on that rather than on the script.
    """

    def __init__(self, execution_id):
        self.execution_id = execution_id
        self.summary = []
        self.results = {}
        self.bytea_as_hex = False
        self.explain_results = None
        self.explain_error = None
        self.editable_results = {}
        self.saved_keys = {}
        self.is_cancelled = False
        self.is_current = True


# The statements that start or end a transaction.
_TRANSACTION_COMMANDS = ('BEGIN', 'START', 'COMMIT', 'END', 'ROLLBACK',
                         'ABORT')
# What the server returns for those that end one, or go back to a savepoint.
_TRANSACTION_END_TAGS = ('COMMIT', 'ROLLBACK', 'PREPARE TRANSACTION')
# Those that end one and can start the next with AND CHAIN, with the name that
# the server's error has for them.
_CHAIN_COMMANDS = {'COMMIT': 'COMMIT', 'END': 'COMMIT',
                   'ROLLBACK': 'ROLLBACK', 'ABORT': 'ROLLBACK'}
_PARAMETER = re.compile(r'\$\d')


class _ExplainRun:
    """
    Runs the statements of a script to get their plans, see
    Connection.execute_explain().

    * results - describes each statement that is done.
    * cursor - the one of the last statement that was run.
    """

    def __init__(self, connection, execution, statements, options):
        self.connection = connection
        self.conn = connection.conn
        self.execution = execution
        self.statements = statements
        self.options = options
        self.results = []
        self.cursor = None
        self._current = None
        self._event_loop = None
        # Whether the transaction that is open was started here.
        self._own_transaction = False

    def execute(self):
        """
        Returns:
            The cursor of the last statement that has a plan, if any, or else
            of the last one that was run.
        """
        # On Windows each event loop takes a TCP port that stays in use for
        # minutes, so with one for each statement a long script would use up
        # all of them, and wait forever.
        self._event_loop = asyncio.new_event_loop()
        try:
            if self.options.get('analyze'):
                cur = self._analyze()
            else:
                cur = self._explain()
        finally:
            if self.cursor is not None:
                self.cursor.event_loop = None
            self._event_loop.close()
        if cur is None:
            # poll() needs one, even if nothing was run.
            return self.conn.cursor()
        cur.event_loop = None
        return cur

    def _get_cursor(self):
        cur = self.conn.cursor()
        cur.event_loop = self._event_loop
        return cur

    def get_position(self):
        """Return where the statement that failed is in the script."""
        if self._current is None:
            return {}
        index, statement = self._current
        return {
            'statement_index': index,
            'statement_start': statement['start'],
            'statement_start_line': statement['start_line'],
            'statement_start_col': statement['start_col'],
            'explain_prefix_length': statement['prefix_length']
        }

    def _explain(self):
        """
        Get the plans in a read-only transaction that is undone. The server
        may call functions to make a plan, and they could change data if they
        are wrongly marked as immutable. Undoing that is not enough, as it
        does not reset a sequence.
        """
        in_transaction = self._status() != TransactionStatus.IDLE
        if in_transaction:
            self._send('SAVEPOINT pgadmin_explain')
            undo = ('ROLLBACK TO SAVEPOINT pgadmin_explain',
                    'RELEASE SAVEPOINT pgadmin_explain')
        else:
            self._send('BEGIN')
            undo = ('ROLLBACK',)

        cur = None
        try:
            # Unlike READ WRITE, this is allowed after other queries, and going
            # back to the savepoint undoes it.
            self._send('SET TRANSACTION READ ONLY')
            for index, statement in enumerate(self.statements):
                if statement['explainable']:
                    cur = self._run(index, statement)
                else:
                    self._add(index, statement, 'skipped', message=gettext(
                        'Skipped, as EXPLAIN gives no plan for this '
                        'statement. It was not run.'))
        except psycopg.Error:
            self._undo(undo)
            raise
        for query in undo:
            self._send(query)
        return cur

    def _analyze(self):
        """
        Run the statements. A script run as a whole is one transaction if it
        doesn't start any itself, so one is started here for the same effect.
        """
        cur = plan_cur = None
        try:
            for index, statement in enumerate(self.statements):
                command = statement['words'][0] if statement['words'] else ''
                if len(self.statements) > 1 and \
                        self._status() == TransactionStatus.IDLE and \
                        command not in _TRANSACTION_COMMANDS:
                    self._send('BEGIN')
                    self._own_transaction = True
                cur = self._run(index, statement)
                if self.results[-1]['plan'] is not None:
                    plan_cur = cur
                if command in ('BEGIN', 'START'):
                    # It is up to the script, or the user, to end it.
                    self._own_transaction = False
            self._current = None
            if self._own_transaction and \
                    self._status() != TransactionStatus.IDLE:
                self._check_cancelled()
                self._send('COMMIT')
        except psycopg.Error:
            if self._own_transaction:
                self._undo(('ROLLBACK',))
            raise
        return plan_cur or cur

    def _run(self, index, statement):
        self._current = (index, statement)
        self._check_cancelled()
        self._check_chain(statement['words'])
        cur = self.cursor = self._get_cursor()
        query = statement['query'].encode(self.connection.python_encoding)
        current_app.logger.log(
            25, 'Execute (explain) on #{0} - {1}:\n{2}'.format(
                self.connection.manager.sid, self.connection.conn_id,
                statement['query']))
        if self.options.get('generic_plan') and \
                _PARAMETER.search(statement['sql']):
            # Its parameters have no values, which only works this way.
            cur.execute(query)
        else:
            # Should a script not be split as the server would, it must not
            # run what comes after the EXPLAIN.
            cur.execute_single(query)

        plan = self._get_plan(cur)
        result = cur.pgresult
        has_rows = result is not None and \
            result.status == ExecStatus.TUPLES_OK
        # The script may have an EXPLAIN of its own.
        has_plan = statement['explainable'] or plan is not None
        self._add(
            index, statement, 'ok' if has_plan else 'not_explainable',
            command_tag=cur.statusmessage,
            rows_affected=None if has_rows or result is None
            else result.command_tuples,
            plan=plan,
            message=None if has_plan else gettext(
                'EXPLAIN gives no plan for this statement. It was run.'))
        self._current = None
        return cur

    def _add(self, index, statement, status, command_tag=None,
             rows_affected=None, plan=None, message=None):
        self.results.append({
            'statement_index': index,
            'sql': statement['sql'],
            'statement_start': statement['start'],
            'statement_start_line': statement['start_line'],
            'statement_start_col': statement['start_col'],
            'status': status,
            'command_tag': command_tag,
            'rows_affected': rows_affected,
            'plan': plan,
            'message': message
        })

    @staticmethod
    def _get_plan(cur):
        """Return the plan if the result is one in JSON format."""
        columns = cur.description
        if not columns or len(columns) != 1 or \
                columns[0].name != 'QUERY PLAN' or cur.rowcount != 1:
            return None
        plan = cur.fetchall(_tupples=True)[0][0]
        # Leave the row for poll() to read.
        cur.scroll(0)
        try:
            return json.loads(plan) if isinstance(plan, str) else plan
        except ValueError:
            return None

    def _check_cancelled(self):
        if self.execution.is_cancelled:
            raise psycopg.errors.QueryCanceled(
                gettext('The script was cancelled.'))

    def _check_chain(self, words):
        """
        Refuse to chain the transaction started here, as the server does when
        the script is run. What follows would be committed otherwise.
        """
        if self._own_transaction and words[-2:] == ['AND', 'CHAIN'] and \
                words[0] in _CHAIN_COMMANDS:
            raise psycopg.errors.NoActiveSqlTransaction(gettext(
                '%(command)s AND CHAIN can only be used in transaction '
                'blocks', command=_CHAIN_COMMANDS[words[0]]))

    def _status(self):
        return self.conn.info.transaction_status

    def _send(self, query):
        self._get_cursor().execute_single(query)

    def _undo(self, queries):
        """
        End what was started after an error, which is the one to report.
        """
        for query in queries:
            # A request to cancel the script may arrive only now.
            for _ in range(2):
                if self._status() not in (TransactionStatus.INTRANS,
                                          TransactionStatus.INERROR):
                    return
                try:
                    self._send(query)
                    break
                except psycopg.Error as e:
                    current_app.logger.warning(
                        'Failed to undo the script: {0}'.format(e))


class Connection(BaseConnection):
    """
    class Connection(object)

        A wrapper class, which wraps the psycopg3 connection object, and
        delegate the execution to the actual connection object, when required.

    Methods:
    -------
    * connect(**kwargs)
      - Connect the PostgreSQL/EDB Postgres Advanced Server using the psycopg3
      driver

    * execute_scalar(query, params, formatted_exception_msg)
      - Execute the given query and returns single datum result

    * execute_async(query, params, formatted_exception_msg)
      - Execute the given query asynchronously and returns result.

    * execute_void(query, params, formatted_exception_msg)
      - Execute the given query with no result.

    * execute_2darray(query, params, formatted_exception_msg)
      - Execute the given query and returns the result as a 2 dimensional
        array.

    * execute_dict(query, params, formatted_exception_msg)
      - Execute the given query and returns the result as an array of dict
        (column name -> value) format.

    * connected()
      - Get the status of the connection.
        Returns True if connected, otherwise False.

    * reset()
      - Reconnect the database server (if possible)

    * transaction_status()
      - Transaction Status

    * ping()
      - Ping the server.

    * _release()
      - Release the connection object of psycopg3

    * _reconnect()
      - Attempt to reconnect to the database

    * _wait(conn)
      - This method is used to wait for asynchronous connection. This is a
        blocking call.

    * _wait_timeout(conn)
      - This method is used to wait for asynchronous connection with timeout.
        This is a non blocking call.

    * poll(formatted_exception_msg)
      - This method is used to poll the data of query running on asynchronous
        connection.

    * status_message()
      - Returns the status message returned by the last command executed on
      the server.

    * rows_affected()
      - Returns the no of rows affected by the last command executed on
      the server.

    * cancel_transaction(conn_id, did=None)
      - This method is used to cancel the transaction for the
        specified connection id and database id.

    * messages()
      - Returns the list of messages/notices sends from the PostgreSQL database
        server.

    * _formatted_exception_msg(exception_obj, formatted_msg)
      - This method is used to parse the psycopg.Error object and returns the
        formatted error message if flag is set to true else return
        normal error message.

    * check_notifies(required_polling)
      - Check for the notify messages by polling the connection or after
        execute is there in notifies.

    * get_notifies()
      - This function will returns list of notifies received from database
        server.

    * pq_encrypt_password_conn()
      - This function will return the encrypted password for database server
      - greater than or equal to 10.
    """
    # The script whose results are kept, if any (see _Execution).
    __execution = None
    UNAUTHORIZED_REQUEST = gettext("Unauthorized request.")
    CURSOR_NOT_FOUND = \
        gettext("Cursor could not be found for the async connection.")
    ARGS_STR = "{0}#{1}"
    # Set by manager.update() when it takes this connection out of the
    # manager's map; such a connection is never published again.
    superseded = False

    def __init__(self, manager, conn_id, db, **kwargs):
        assert (manager is not None)
        assert (conn_id is not None)

        auto_reconnect = kwargs.get('auto_reconnect', True)
        async_ = kwargs.get('async_', 0)
        use_binary_placeholder = kwargs.get('use_binary_placeholder', False)
        array_to_string = kwargs.get('array_to_string', False)

        self.conn_id = conn_id
        self.manager = manager
        self.db = db if db is not None else manager.db
        self.conn = None
        self.auto_reconnect = auto_reconnect
        self.async_ = async_
        self.__async_cursor = None
        # The throwaway cursor execute_void() last made the async cursor
        # in place of a server-side one, if any.
        self.__transaction_control_cursor = None
        self.__async_query_id = None
        self.__async_query_error = None
        self.__async_bytea_as_hex = False
        self.__backend_pid = None
        self.execution_aborted = False
        # Weak references to the generators of downloads, which read rows from
        # the async cursor. Not a WeakSet: before Python 3.14 that fails when
        # another thread changes it while it is read.
        self.__downloads = []
        self.row_count = 0
        self.__notices = None
        self.__notifies = None
        self.password = None
        # This flag indicates the connection status (connected/disconnected).
        self.wasConnected = False
        # This flag indicates the connection reconnecting status.
        self.reconnecting = False
        # Set when the saved password could not be decrypted and was dropped
        self.saved_password_discarded = False
        # Set when the last attempt to open a connection failed because the
        # user has to sign in to pgAdmin again (see OAuthSignInRequired).
        self.sign_in_again = False
        # Set when the last attempt failed because the SSH tunnel could not
        # be created, as opposed to failing once the tunnel was up.
        self.tunnel_auth_failed = False
        self.use_binary_placeholder = use_binary_placeholder
        self.array_to_string = array_to_string
        self.qtLiteral = get_driver(config.PG_DEFAULT_DRIVER).qtLiteral
        self._autocommit = True

        super(Connection, self).__init__()

    def as_dict(self):
        """
        Returns the dictionary object representing this object.
        """
        # In case, it cannot be auto reconnectable, or already been released,
        # then we will return None.
        if not self.auto_reconnect and not self.conn:
            return None

        res = dict()
        res['conn_id'] = self.conn_id
        res['database'] = self.db
        res['async_'] = self.async_
        res['wasConnected'] = self.wasConnected
        res['auto_reconnect'] = self.auto_reconnect
        res['use_binary_placeholder'] = self.use_binary_placeholder
        res['array_to_string'] = self.array_to_string

        return res

    def __repr__(self):
        return "PG Connection: {0} ({1}) -> {2} (ajax:{3})".format(
            self.conn_id, self.db,
            'Connected' if self.conn and not self.conn.closed else
            "Disconnected",
            self.async_
        )

    def __str__(self):
        return self.__repr__()

    def _check_user_password(self, kwargs):
        """
        Check user and password.
        """
        password = None
        encpass = None
        is_update_password = True

        if 'user' in kwargs and kwargs['password']:
            password = kwargs['password']
            kwargs.pop('password')
            is_update_password = False
        else:
            if 'encpass' in kwargs:
                encpass = kwargs['encpass']
            else:
                encpass = kwargs['password'] if 'password' in kwargs else None

        return password, encpass, is_update_password

    def _decode_password(self, encpass, manager, password, crypt_key):
        """
        Decrypt the saved password.

        Returns a tuple of (is_error, errmsg, password, discarded). 'discarded'
        is True when the saved password could not be decrypted and was thrown
        away; the caller must then drop its copy of the ciphertext too.
        """
        if encpass:
            # Fetch Logged in User Details.
            user = User.query.filter_by(id=current_user.id).first()

            if user is None:
                return True, self.UNAUTHORIZED_REQUEST, password, False

            try:
                password = decrypt(encpass, crypt_key)
                # password is in bytes, for python3 we need it in string
                if isinstance(password, bytes):
                    password = password.decode()
            except DECRYPT_ERRORS as e:
                # The saved password could not be decrypted. This happens
                # when the stored ciphertext was encrypted with a different
                # key (e.g. OIDC/OAuth2 logins where the derived encryption
                # key changed between sessions), leaving un-decodable bytes
                # (typically a "'utf-8' codec can't decode byte 0x.." error).
                # Instead of failing every connection attempt permanently,
                # discard the bad saved password and continue so the user is
                # prompted for the password again.
                current_app.logger.warning(
                    'Ignoring the saved password of the server (#{0}) as it '
                    'could not be decrypted. The user will be prompted for '
                    'the password. Error: {1}'.format(
                        getattr(manager, 'sid', None), str(e)),
                    exc_info=True
                )
                # Clear the cached ciphertext held by this connection and the
                # manager. This only affects callers that reconnect without
                # supplying a password (e.g. restoring connections); the main
                # connect route reloads server.password from the
                # configuration database through manager.update(), so the
                # user is still prompted there.
                self.password = None
                manager.password = None
                self.saved_password_discarded = True
                manager.saved_password_discarded = True
                return False, '', None, True
        return False, '', password, False

    def _open_physical_connection(self, password, database, user, open_):
        """
        Open one physical connection with the credentials of the server's
        authentication method.

        The credentials come from the token authentication registry and
        are obtained before the Kerberos lock is taken, as a token may need
        a request to the identity provider. Holding the lock, it builds the
        connection string for database and user with the password to use,
        and returns open_(connection_string) while the credentials are in
        scope, with the settings it checked and the manager's settings
        generation, for _publish_unless_superseded().
        Raises OAuthTokenError when the token cannot be obtained.

        The token was checked against the manager's method, host and
        connection parameters as they were before the request, which may
        take a while. Should a manager.update() have changed them in
        between, the connection is refused rather than send the token to
        a destination that was not checked. The manager's settings lock
        is held from that comparison until the connection string is
        built, so no update() can come between them.
        """
        manager = self.manager
        checked = (manager.auth_method, manager.host, manager.port,
                   copy.deepcopy(manager.connection_params),
                   manager.settings_generation)
        credentials = connection_credentials(
            checked[0], checked[3], password, checked[1])
        with ConnectionLocker(manager.kerberos_conn):
            with credentials.scope() as conn_password:
                with manager.settings_lock:
                    if not self._settings_unchanged(checked):
                        raise OAuthTokenError(_settings_changed_message())
                    connection_string = manager.create_connection_string(
                        database, user, conn_password)
                return open_(connection_string), checked

    def _settings_unchanged(self, checked):
        """
        Whether the manager's settings still match checked, the (method,
        host, port, connection parameters, generation) a connection attempt
        started with.
        The caller holds the manager's settings lock. A token attempt
        needs all four unchanged, as its token was checked against them;
        any attempt needs the method unchanged, as its credential is that
        method's.
        """
        manager = self.manager
        # As in connection_credentials(), any method but password carries
        # a token.
        if checked[0] in (None, '', AUTH_METHOD_PASSWORD):
            return manager.auth_method in (None, '', AUTH_METHOD_PASSWORD)
        return (manager.auth_method, manager.host, manager.port,
                manager.connection_params) == checked[:4]

    def _publish_unless_superseded(self, pg_conn, checked, publish,
                                   is_async=False):
        """
        Call publish(), which makes pg_conn this connection's, while no
        manager.update() has run since checked, the settings pg_conn was
        opened with, nor superseded this connection, and return None.
        When one ran while it opened, or superseded it, close
        pg_conn (an AsyncConnection when is_async) instead and return the
        message to report: any update(), whatever it changed, released
        only the connections it found published, so this one would stay
        open.
        The check and publish() hold the settings lock, so an update()
        that comes after them finds the connection published.
        """
        with self.manager.settings_lock:
            if not self.superseded and \
                    self.manager.settings_generation == checked[4]:
                publish()
                return None
        if is_async:
            async def _close():
                await pg_conn.close()
            asyncio.run(_close())
        else:
            pg_conn.close()
        return _settings_changed_message()

    def _token_error_message(self, exc, action=''):
        """
        Record that a token error needs a new sign-in, if it does, log it
        (without any token) and return the message to report. action,
        when given, follows "Token authentication failed" in the log.
        """
        self.sign_in_again = isinstance(exc, OAuthSignInRequired)
        current_app.logger.warning(
            "Token authentication failed%s for server %s: %s",
            action, self.manager.sid, exc)
        return str(exc)

    def connect(self, **kwargs):
        self.sign_in_again = False
        self.tunnel_auth_failed = False
        if self.conn:
            if self.conn.closed:
                self.conn = None
            else:
                return True, None

        manager = self.manager

        crypt_key_present, crypt_key = get_crypt_key()
        if not crypt_key_present:
            raise CryptKeyMissing()
        password, encpass, is_update_password = \
            self._check_user_password(kwargs)

        tunnel_password = kwargs['tunnel_password'] if 'tunnel_password' in \
                                                       kwargs else ''

        # Check SSH Tunnel needs to be created
        tunnel_created_here = False
        if manager.use_ssh_tunnel == 1 and not manager.tunnel_created:
            status, error = manager.create_ssh_tunnel(tunnel_password)
            if not status:
                self.tunnel_auth_failed = True
                return False, error
            tunnel_created_here = True

        # Check SSH Tunnel is alive or not.
        if manager.use_ssh_tunnel == 1:
            manager.check_ssh_tunnel_alive()

        if is_update_password:
            if encpass is None:
                encpass = self.password or getattr(manager, 'password', None)

            self.password = encpass

        # Reset the existing connection password
        if self.reconnecting is not False:
            self.password = None

        if not crypt_key_present:
            raise CryptKeyMissing()

        self.saved_password_discarded = False
        is_error, errmsg, password, discarded = self._decode_password(
            encpass, manager, password, crypt_key)
        if is_error:
            return False, errmsg

        if discarded:
            # Don't let the stale ciphertext skip the passexec fallback, or
            # be written back to the manager after a successful connection.
            encpass = None

        # If no password credential is found then connect request might come
        # from Query tool, ViewData grid, debugger, etc. In that case, fall
        # back to using the password returned from manager.passexec.
        # A token method takes no password, so its command is not run.
        passfile = manager.get_connection_param_value('passfile')
        if not password and not encpass and manager.passexec and \
                not is_token_auth_method(manager.auth_method):
            if not passfile:
                password = manager.passexec.get()
            else:
                current_app.logger.warning(
                    'Ignoring passexec in favor of the specified passfile '
                    f'({passfile!r}).'
                )

        # create_connection_string() automatically picks up the passfile from
        # connection parameters. Warn if that differs from the passfile kwarg.
        passfile_kwarg = kwargs.get('passfile', None)
        if passfile_kwarg and passfile_kwarg != passfile:
            current_app.logger.warning(
                'Conflicting passfiles specified through keyword arguments '
                f'({passfile_kwarg!r}) and connection parameters '
                f'({passfile!r}); using the latter.'
            )

        try:
            database = self.db
            if 'user' in kwargs and kwargs['user']:
                user = kwargs['user']
            else:
                user = manager.user
            conn_id = self.conn_id

            import os
            os.environ['PGAPPNAME'] = '{0} - {1}'.format(
                config.APP_NAME, conn_id)

            ssl_key = get_complete_file_path(
                manager.get_connection_param_value('sslkey'))
            sslmode = manager.get_connection_param_value('sslmode')
            if ssl_key and sslmode in \
                    ['require', 'verify-ca', 'verify-full']:
                ssl_key_file_permission = \
                    int(oct(os.stat(ssl_key).st_mode)[-3:])
                if ssl_key_file_permission > 600:
                    os.chmod(ssl_key, 0o600)

            def open_connection(connection_string):
                if self.async_:
                    autocommit = True
                    if 'auto_commit' in kwargs:
                        autocommit = kwargs['auto_commit']

                    async def connectdbserver():
                        return await psycopg.AsyncConnection.connect(
                            connection_string,
                            cursor_factory=AsyncDictCursor,
                            autocommit=autocommit,
                            prepare_threshold=manager.prepare_threshold
                        )

                    async_conn = asyncio.run(connectdbserver())
                    async_conn.server_cursor_factory = AsyncDictServerCursor
                    return async_conn

                return psycopg.Connection.connect(
                    connection_string,
                    cursor_factory=DictCursor,
                    prepare_threshold=manager.prepare_threshold,
                )

            try:
                pg_conn, checked = self._open_physical_connection(
                    password, database, user, open_connection)
            except OAuthTokenError as exc:
                # No connection was attempted, so a tunnel other
                # connections still use stays up while the user retries.
                if tunnel_created_here and not manager.has_live_connection():
                    manager.stop_ssh_tunnel()
                return False, self._token_error_message(exc)

        except PermissionError as e:
            # A connection file path that escapes the user's storage
            # directory (see get_complete_file_path()).
            manager.stop_ssh_tunnel()
            return False, str(e)
        except psycopg.Error as e:
            manager.stop_ssh_tunnel()
            if hasattr(e, 'pgerror'):
                msg = e.pgerror
            elif e.diag.message_detail:
                msg = e.diag.message_detail
            else:
                msg = str(e)
            current_app.logger.info(
                "Failed to connect to the database server(#{server_id}) for "
                "connection ({conn_id}) with error message as below"
                ":{msg}".format(
                    server_id=self.manager.sid,
                    conn_id=conn_id,
                    msg=msg
                )
            )
            if discarded:
                msg = gettext(
                    "The saved password could not be decrypted; please enter "
                    "it again.\n{0}").format(msg)
            return False, msg

        # Overwrite connection notice attr to support
        # more than 50 notices at a time
        pg_conn.notices = deque([], self.ASYNC_NOTICE_MAXLENGTH)
        pg_conn.add_notify_handler(self.check_notifies)
        pg_conn.add_notice_handler(self.get_notices)

        def publish():
            self.conn = pg_conn
            self.wasConnected = True

        superseded = self._publish_unless_superseded(
            pg_conn, checked, publish, bool(self.async_))
        if superseded:
            return False, superseded
        try:
            status, msg = self._initialize(conn_id, **kwargs)
        except Exception as e:
            manager.stop_ssh_tunnel()
            current_app.logger.exception(e)
            self.conn = None
            if not self.reconnecting:
                self.wasConnected = False
            raise e

        if status and is_update_password:
            manager._update_password(encpass)
            # Persist the corrected in-memory password to the Flask
            # session. Driver.managers is only an in-process cache, so
            # without this a fresh worker process handling a later
            # request (e.g. opening the Query Tool, in a multi-worker
            # deployment) would restore the stale pre-fix manager from
            # the session and lose the corrected password, re-triggering
            # the password prompt indefinitely. See issue #10128.
            manager.update_session()
        else:
            if not self.reconnecting and is_update_password:
                self.wasConnected = False

        return status, msg

    def _set_auto_commit(self, kwargs):
        """
        autocommit flag does not work with asynchronous connections.
        By default asynchronous connection runs in autocommit mode.
        :param kwargs:
        :return:
        """
        if self.async_ == 0:
            if 'autocommit' in kwargs and kwargs['autocommit'] is False:
                self.conn.autocommit = False
            else:
                self.conn.autocommit = True

    def _set_role(self, manager, cur, conn_id, **kwargs):
        """
        Set role
        :param manager:
        :param cur:
        :param conn_id:
        :return:
        """
        is_set_role = False
        role = None
        status = None

        if 'role' in kwargs and kwargs['role']:
            is_set_role = True
            role = kwargs['role']
        elif manager.role:
            is_set_role = True
            role = manager.role

        if is_set_role:
            _query = "SELECT rolname from pg_catalog.pg_roles " \
                     "WHERE rolname = {0}" \
                     "".format(self.qtLiteral(role, self.conn))
            _status, res = self.execute_scalar(_query)

            if res:
                status = self._execute(cur, "SET ROLE TO {0}".format(
                    self.qtLiteral(role, self.conn)))
            else:
                # If role is not found then set the status to role
                # for showing the proper error message
                status = role

            if status is not None:
                if self.conn:
                    self.conn.close()
                self.conn = None
                current_app.logger.error(
                    "Connect to the database server (#{server_id}) for "
                    "connection ({conn_id}), but - failed to setup the role "
                    " {msg}".format(
                        server_id=self.manager.sid,
                        conn_id=conn_id,
                        msg=status
                    )
                )
                return True, \
                    _(
                        "Failed to setup the role \n{0}"
                    ).format(status)
        return False, ''

    def _execute(self, cur, query, params=None):
        formatted_exception_msg = self._formatted_exception_msg
        try:
            self.__internal_blocking_execute(cur, query, params)
        except psycopg.Error as pe:
            cur.close_cursor()
            return formatted_exception_msg(pe, False)
        return None

    def _initialize(self, conn_id, **kwargs):
        self.execution_aborted = False
        self.__backend_pid = self.conn.info.backend_pid

        setattr(g, self.ARGS_STR.format(
            self.manager.sid,
            self.conn_id.encode('utf-8')
        ), None)

        register_string_typecasters(self.conn)

        manager = self.manager

        # autocommit flag does not work with asynchronous connections.
        # By default asynchronous connection runs in autocommit mode.
        self._set_auto_commit(kwargs)

        if self.array_to_string:
            register_array_to_string_typecasters(self.conn)

        # Register type casters for binary data only after registering array to
        # string type casters.
        if self.use_binary_placeholder:
            register_binary_typecasters(self.conn)
        #
        postgres_encoding, self.python_encoding = \
            get_encoding(self.conn.info.encoding)

        status, cur = self.__cursor()

        # Note that we use pg_show_all_settings()/set_config for setting
        # bytea_output as a convenience hack for those running on old,
        # unsupported versions of PostgreSQL 'cos we're nice like that.
        status = self._execute(
            cur,
            "SET DateStyle=ISO; "
            "SET client_min_messages=notice; "
            "SELECT set_config('bytea_output','hex',false)"
            " FROM pg_show_all_settings()"
            " WHERE name = 'bytea_output'; "
            "SET client_encoding='{0}';".format(postgres_encoding)
        )

        if status is not None:
            if self.conn:
                self.conn.close()
            self.conn = None

            return False, status

        is_error, errmsg = self._set_role(manager, cur, conn_id, **kwargs)
        if is_error:
            return False, errmsg

        # Check database version every time on reconnection
        status = self._execute(cur, "SELECT version()")

        if status is not None:
            if self.conn:
                self.conn.close()
            self.conn = None
            self.wasConnected = False
            current_app.logger.error(
                "Failed to fetch the version information on the "
                "established connection to the database server "
                "(#{server_id}) for '{conn_id}' with below error "
                "message:{msg}".format(
                    server_id=self.manager.sid,
                    conn_id=conn_id,
                    msg=status)
            )
            return False, status

        if cur.rowcount > 0:
            row = cur.fetchmany(1)[0]
            manager.ver = row['version']
            manager.sversion = self.conn.info.server_version

        status = self._execute(cur, """
SELECT
    db.oid as did, db.datname, db.datallowconn,
    pg_encoding_to_char(db.encoding) AS serverencoding,
    has_database_privilege(db.oid, 'CREATE') as cancreate,
    datistemplate
FROM
    pg_catalog.pg_database db
WHERE db.datname = current_database()""")

        if status is None:
            manager.db_info = manager.db_info or dict()
            if cur.rowcount > 0:
                res = cur.fetchmany(1)[0]
                manager.db_info[res['did']] = res.copy()

                # We do not have database oid for the maintenance database.
                if len(manager.db_info) == 1:
                    manager.did = res['did']

                if manager.sversion >= 120000:
                    status = self._execute(cur, """
        SELECT
             gss_authenticated, encrypted
        FROM
            pg_catalog.pg_stat_gssapi
        WHERE pid = pg_backend_pid()""")
                    if status is None and cur.get_rowcount() > 0:
                        res_enc = cur.fetchmany(1)[0]
                        manager.db_info[res['did']]['gss_authenticated'] =\
                            res_enc['gss_authenticated']
                        manager.db_info[res['did']]['gss_encrypted'] = \
                            res_enc['encrypted']

                        if len(manager.db_info) == 1:
                            manager.gss_authenticated = \
                                res_enc['gss_authenticated']
                            manager.gss_encrypted = res_enc['encrypted']

        self._set_user_info(cur, manager, **kwargs)

        self._set_server_type_and_password(kwargs, manager)

        ret_msg = self.execute_post_connection_sql(cur, manager)

        manager.update_session()

        return True, ret_msg

    def _set_user_info(self, cur, manager, **kwargs):
        """
        Set user info.
        :param cur:
        :param manager:
        :return:
        """
        status = self._execute(cur, """
        SELECT
            roles.oid as id, roles.rolname as name,
            roles.rolsuper as is_superuser,
            CASE WHEN roles.rolsuper THEN true ELSE roles.rolcreaterole END as
            can_create_role,
            CASE WHEN roles.rolsuper THEN true
            ELSE roles.rolcreatedb END as can_create_db,
            CASE WHEN 'pg_signal_backend'=ANY(ARRAY(WITH RECURSIVE cte AS (
            SELECT pg_roles.oid,pg_roles.rolname FROM pg_catalog.pg_roles
                WHERE pg_roles.oid = roles.oid
            UNION ALL
            SELECT m.roleid,pgr.rolname FROM cte cte_1
                JOIN pg_catalog.pg_auth_members m ON m.member = cte_1.oid
                JOIN pg_catalog.pg_roles pgr ON pgr.oid = m.roleid)
            SELECT rolname  FROM cte)) THEN True
            ELSE False END as can_signal_backend
        FROM
            pg_catalog.pg_roles as roles
        WHERE
            rolname = current_user""")

        if status is None and 'user' not in kwargs:
            manager.user_info = dict()
            if cur.get_rowcount() > 0:
                manager.user_info = cur.fetchmany(1)[0]

    def _set_server_type_and_password(self, kwargs, manager):
        """
        Set server type
        :param kwargs:
        :param manager:
        :return:
        """
        if 'password' in kwargs:
            manager.password = kwargs['password']

        server_types = None
        if 'server_types' in kwargs and isinstance(
                kwargs['server_types'], list):
            server_types = manager.server_types = kwargs['server_types']

        if server_types is None:
            from pgadmin.browser.server_groups.servers.types import ServerType
            server_types = ServerType.types()

        for st in server_types:
            if st.stype == 'ppas':
                if st.instance_of(manager.ver):
                    manager.server_type = st.stype
                    manager.server_cls = st
                    break
            else:
                if st.instance_of():
                    manager.server_type = st.stype
                    manager.server_cls = st
                    break

    def execute_post_connection_sql(self, cur, manager):
        # Execute post connection SQL if provided in the server dialog
        errmsg = None
        if manager.post_connection_sql and manager.post_connection_sql != '':
            status = self._execute(cur, manager.post_connection_sql)
            if status is not None:
                # Log the raw PG-returned text so the server log stays
                # human-readable. HTML-escape only the value that crosses
                # into the JSON response, where downstream consumers may
                # render it as HTML.
                current_app.logger.error(
                    "Failed to execute the post connection SQL "
                    "with below error message:\n%s", status)
                errmsg = gettext(
                    "Failed to execute the post connection SQL "
                    "with below error message:\n{msg}").format(
                    msg=sanitize_external_text(status))
        return errmsg

    def __cursor(self, server_cursor=False, scrollable=False):

        if not get_crypt_key()[0] and config.SERVER_MODE:
            raise CryptKeyMissing()

        # Check SSH Tunnel is alive or not. If used by the database
        # server for the connection.
        if self.manager.use_ssh_tunnel == 1:
            self.manager.check_ssh_tunnel_alive()

        if self.wasConnected is False:
            raise ConnectionLost(
                self.manager.sid,
                self.db,
                None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
            )
        cur = getattr(g, self.ARGS_STR.format(
            self.manager.sid,
            self.conn_id.encode('utf-8')
        ), None)

        if self.connected() and cur and not cur.closed:
            if not server_cursor or (
                    server_cursor and type(cur) is AsyncDictServerCursor):
                return True, cur

        if not self.connected():
            errmsg = ""

            current_app.logger.warning(
                "Connection to database server (#{server_id}) for the "
                "connection - '{conn_id}' has been lost.".format(
                    server_id=self.manager.sid,
                    conn_id=self.conn_id
                )
            )

            if self.auto_reconnect and not self.reconnecting:
                self.__attempt_execution_reconnect(None)
            else:
                raise ConnectionLost(
                    self.manager.sid,
                    self.db,
                    None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
                )

        try:
            if server_cursor:
                # Providing name to cursor will create server side cursor.
                cursor_name = "CURSOR:{0}".format(self.conn_id)
                self.conn.server_cursor_factory = AsyncDictServerCursor
                cur = self.conn.cursor(
                    name=cursor_name,
                    scrollable=scrollable
                )
            else:
                cur = self.conn.cursor(scrollable=scrollable)
        except psycopg.Error as pe:
            current_app.logger.exception(pe)
            errmsg = gettext(
                "Failed to create cursor for psycopg3 connection with error "
                "message for the server#{1}:{2}:\n{0}"
            ).format(
                str(pe), self.manager.sid, self.db
            )

            current_app.logger.error(errmsg)
            if self.conn.closed:
                self.conn = None
                if self.auto_reconnect and not self.reconnecting:
                    current_app.logger.info(
                        gettext(
                            "Attempting to reconnect to the database server "
                            "(#{server_id}) for the connection - '{conn_id}'."
                        ).format(
                            server_id=self.manager.sid,
                            conn_id=self.conn_id
                        )
                    )
                    return self.__attempt_execution_reconnect(
                        self.__cursor, server_cursor
                    )
                else:
                    raise ConnectionLost(
                        self.manager.sid,
                        self.db,
                        None if self.conn_id[0:3] == 'DB:'
                        else self.conn_id[5:]
                    )

        setattr(
            g, self.ARGS_STR.format(
                self.manager.sid, self.conn_id.encode('utf-8')
            ), cur
        )

        return True, cur

    def reset_cursor_at(self, position):
        """
        This function is used to reset the cursor at the given position
        """
        cur = self.__async_cursor
        if not cur:
            current_app.logger.log(
                25,
                'Cursor not found in reset_cursor_at method')

        try:
            cur.scroll(position, mode='absolute')
        except psycopg.Error:
            # bypassing the error as cursor tried to scroll on the
            # specified position, but end of records found
            current_app.logger.log(
                25,
                'Failed to reset cursor in reset_cursor_at method')
        except IndexError as e:
            current_app.logger.log(
                25,
                'Psycopg3 Cursor: {0}'.format(str(e)))

    def __internal_blocking_execute(self, cur, query, params, prepare=None):
        """
        This function executes the query using cursor's execute function,
        but in case of asynchronous connection we need to wait for the
        transaction to be completed. If self.async_ is 1 then it is a
        blocking call.

        Args:
            cur: Cursor object
            query: SQL query to run.
            params: Extra parameters
            prepare: force the query through PostgreSQL's PREPARE step
                (extended query protocol) when True. Unlike the simple
                query protocol, the server rejects more than one SQL
                statement in a single Parse message, so this is used by
                callers that must guarantee a single statement is
                executed regardless of how a client-side SQL lexer
                would have classified the text.
        """

        query = query.encode(self.python_encoding)
        try:
            cur.execute(query, params, prepare=prepare)
        except psycopg.Error as pe:
            self._close_if_disconnected(pe)
            raise

    def _close_if_disconnected(self, err):
        """
        Close the connection when err shows the transport to the server
        failed but libpq has not marked the connection as bad.

        Some socket errors (for example EADDRNOTAVAIL after a network
        change) leave libpq reporting the connection as open whilst it is
        still waiting for the result of the failed query, so every later
        query fails with "another command is already in progress" and
        connected() never notices. Closing it lets the callers' existing
        reconnect handling take over.

        Errors the server reported carry a SQLSTATE and are left alone,
        whatever their text says: libpq reports a socket failure without
        one.
        """
        if not self.conn or self.conn.closed or \
                getattr(err, 'sqlstate', None) or \
                not self.is_disconnected(err):
            return

        current_app.logger.warning(
            "Closing the connection to the database server (#{server_id}) "
            "for the connection - '{conn_id}' after a transport "
            "error.".format(
                server_id=self.manager.sid,
                conn_id=self.conn_id
            )
        )
        try:
            if self.async_ == 1:
                self._close_async()
            else:
                self.conn.close()
        except Exception as e:
            current_app.logger.warning(
                'Failed to close the connection after a transport '
                'error: {0}'.format(str(e)))

    def execute_on_server_as_csv(self, records=2000, result_cursor=None):
        """
        To fetch query result and generate CSV output

        Args:
            params: Additional parameters
            records: Number of initial records
            result_cursor: the result to read, from get_result_cursor(),
            rather than that of the last query
        Returns:
            Generator response
        """
        cur = result_cursor or self.__async_cursor
        if not cur:
            return False, self.CURSOR_NOT_FOUND

        if self.conn.pgconn.connect_poll() != 3:
            return False, gettext(
                "Asynchronous query execution/operation underway."
            )

        encoding = self.python_encoding
        query = None
        try:
            query = str(cur.query, encoding) \
                if cur and cur.query is not None else None
        except Exception:
            current_app.logger.warning('Error encoding query with {0}'.format(
                encoding))

        current_app.logger.log(
            25,
            "Execute (with server cursor) by {pga_user} on "
            "{db_user}@{db_host}/{db_name} #{server_id} -  "
            "{conn_id} (Query-id: {query_id}):\n{query}".format(
                pga_user=current_user.email,
                db_user=self.conn.info.user,
                db_host=self.conn.info.host,
                db_name=self.conn.info.dbname,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                query=query,
                query_id=self.__async_query_id
            )
        )

        # http://initd.org/psycopg/docs/cursor.html#cursor.description
        # to avoid no-op
        if cur.description is None:
            return False, \
                gettext('The query executed did not return any data.')

        def handle_null_values(results, replace_nulls_with):
            """
            This function is used to replace null values with the given string

            :param results:
            :param replace_nulls_with: null values will be replaced by this
            string.
            :return: modified result
            """

            temp_results = []
            for row in results:
                res = dict()
                for k, v in row.items():
                    if v is None:
                        res[k] = replace_nulls_with
                    else:
                        res[k] = v
                temp_results.append(res)
            results = temp_results

            return results

        def gen(conn_obj, trans_obj, quote='strings', quote_char="'",
                field_separator=',', replace_nulls_with=None,
                data_format='csv'):

            try:
                cur.scroll(0, mode='absolute')
            except Exception as e:
                print(str(e))
            # Make sure numeric values will be fetched without quoting
            register_numeric_typecasters(cur)
            results = cur.fetchmany(records)

            header = []
            type_codes = []

            for c in cur.ordered_description():
                # This is to handle the case in which column name is non-ascii
                column = c.to_dict()
                header.append(column['name'])
                type_codes.append(column['type_code'])

            if not results:
                # An empty result must still come back in the requested
                # format: JSON/XML consumers expect a (empty) document of
                # that type, not the CSV-era plain-text message under an
                # application/json or application/xml content type.
                if data_format == 'json':
                    yield '[]'
                elif data_format == 'xml':
                    yield ('<?xml version="1.0" encoding="UTF-8"?>\n'
                           '<data_output/>')
                else:
                    yield gettext(
                        'The query executed did not return any data.')
                return

            if data_format in ('json', 'xml') and len(header) == 1 and \
                    len(results) == 1:
                # A genuine single-row, single-column result is written as
                # the bare value, without the usual array/row wrapper, per
                # #3205. Confirm there really is only one row before
                # committing to that shape: a batch boundary can make the
                # first fetchmany() return exactly one row even though more
                # follow.
                more = cur.fetchmany(records)
                if not more:
                    yield _generate_single_value(
                        data_format, results[0].get(header[0]),
                        type_codes[0])
                    return
                results = results + more

            if data_format == 'json':
                yield from _generate_json(cur, records, results)
            elif data_format == 'xml':
                yield from _generate_xml(cur, records, results, header)
            else:
                res_io = StringIO()

                if quote == 'strings':
                    quote = csv.QUOTE_NONNUMERIC
                elif quote == 'all':
                    quote = csv.QUOTE_ALL
                else:
                    quote = csv.QUOTE_NONE

                csv_writer = csv.DictWriter(
                    res_io, fieldnames=header, delimiter=field_separator,
                    quoting=quote,
                    quotechar=quote_char,
                    replace_nulls_with=replace_nulls_with
                )

                csv_writer.writeheader()
                # Replace the null values with given string if configured.
                if replace_nulls_with is not None:
                    results = handle_null_values(results, replace_nulls_with)
                csv_writer.writerows(results)

                yield res_io.getvalue()

                while True:
                    results = cur.fetchmany(records)

                    if not results:
                        break
                    res_io = StringIO()

                    csv_writer = csv.DictWriter(
                        res_io, fieldnames=header, delimiter=field_separator,
                        quoting=quote,
                        quotechar=quote_char,
                        replace_nulls_with=replace_nulls_with
                    )

                    # Replace the null values with given string if configured.
                    if replace_nulls_with is not None:
                        results = handle_null_values(results,
                                                     replace_nulls_with)
                    csv_writer.writerows(results)
                    yield res_io.getvalue()

            try:
                # try to reset the cursor scroll back to where it was,
                # bypass error, if cannot scroll back
                rows_fetched_from = trans_obj.get_fetched_row_cnt()
                cur.scroll(rows_fetched_from, mode='absolute')
            except psycopg.Error:
                # bypassing the error as cursor tried to scroll on the
                # specified position, but end of records found
                pass
            except Exception:
                pass

        def tracked_gen(*args, **kwargs):
            """Remember the download, for has_active_download()."""
            download = gen(*args, **kwargs)
            self.__downloads.append(ref(download, self.__downloads.remove))
            return download

        # Registering back type caster for large size data types to string
        # which was unregistered at starting
        register_string_typecasters(self.conn)
        return True, tracked_gen, self

    def execute_scalar(self, query, params=None,
                       formatted_exception_msg=False):
        status, cur = self.__cursor()
        self.row_count = 0

        if not status:
            return False, str(cur)
        query_id = str(secrets.choice(range(1, 9999999)))

        current_app.logger.log(
            25,
            "Execute (scalar) by {pga_user} on "
            "{db_user}@{db_host}/{db_name} #{server_id} - "
            "{conn_id} (Query-id: {query_id}):\n{query}".format(
                pga_user=current_user.email,
                db_user=self.conn.info.user,
                db_host=self.conn.info.host,
                db_name=self.conn.info.dbname,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                query=query,
                query_id=query_id
            )
        )
        try:
            self.__internal_blocking_execute(cur, query, params)
        except psycopg.Error as pe:
            cur.close_cursor()
            if not self.connected():
                if self.auto_reconnect and not self.reconnecting:
                    return self.__attempt_execution_reconnect(
                        self.execute_scalar, query, params,
                        formatted_exception_msg
                    )
                raise ConnectionLost(
                    self.manager.sid,
                    self.db,
                    None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
                )
            errmsg = self._formatted_exception_msg(pe, formatted_exception_msg)
            current_app.logger.error(
                "Failed to execute query (execute_scalar) for the server "
                "#{server_id} - {conn_id} (Query-id: {query_id}):\n"
                "Error Message:{errmsg}".format(
                    server_id=self.manager.sid,
                    conn_id=self.conn_id,
                    errmsg=errmsg,
                    query_id=query_id
                )
            )
            return False, errmsg
        except Exception:
            print("EXCEPTION.....")

        # If multiple queries are run, make sure to reach
        # the last query result
        while cur.nextset():
            pass  # This loop is empty

        self.row_count = cur.get_rowcount()
        if cur.get_rowcount() > 0:
            res = cur.fetchone()
            if len(res) > 0:
                return True, res[0]

        return True, None

    def release_async_cursor(self):
        if self.__async_cursor and not self.__async_cursor.closed:
            try:
                self.__async_cursor.close_cursor()
            except Exception as e:
                print("EXception==", str(e))

    def begin_execution(self, execution_id=None):
        """
        Free the results kept from the last script, and expect those of the
        script identified by execution_id, if any.
        """
        self.__execution = _Execution(execution_id) if execution_id else None

    def end_current_execution(self):
        """
        Keep the results of the last script although poll() is about to
        report on another statement, i.e. a COMMIT or ROLLBACK.
        """
        if self.__execution is not None:
            self.__execution.is_current = False

    @property
    def execution_id(self):
        """The id of the last script run by the Query Tool, or None."""
        execution = self.__execution
        return execution.execution_id if execution else None

    def get_result_sets(self):
        """
        Describe the results of the last script.

        Returns:
            A dict with the execution_id, the result_sets, whether any of
            them was dropped to stay within the limit, and the index of the
            one poll() reports on (None if it isn't one of them).
        """
        execution = self.__execution
        summary = execution.summary if execution else []
        return {
            'execution_id': execution.execution_id if execution else None,
            'result_sets': summary,
            'result_sets_truncated': any(
                res['kind'] == 'rows' and not res['available']
                for res in summary),
            'active_result_index':
                len(summary) - 1 if summary and execution.is_current else None
        }

    def get_explain_results(self):
        """
        Return a list describing each statement run by execute_explain(), or
        None if the last script wasn't run by it.
        """
        execution = self.__execution
        return execution.explain_results \
            if execution and execution.is_current else None

    def get_explain_error(self):
        """
        Return a dict that tells which statement run by execute_explain()
        failed, if any.
        """
        execution = self.__execution
        return execution.explain_error or {} \
            if execution and execution.is_current else {}

    @property
    def standard_conforming_strings(self):
        """Whether a backslash has no special meaning in a string."""
        return not self.conn or self.conn.info.parameter_status(
            'standard_conforming_strings') != 'off'

    @property
    def rows_truncated(self):
        """
        Whether the last async query returned more rows than were kept, as
        its row_limit was reached.
        """
        cur = self.__async_cursor
        return cur is not None and cur.rows_truncated

    def is_result_editable(self):
        """
        Return False if the last script returned results that must not be
        edited. Only a single result with rows that came last can be, as it
        is the one the details needed to save changes are found for, and only
        if it has all of its rows.
        """
        # Rows that were left out would be missed, e.g. when deleting all.
        if self.rows_truncated:
            return False
        execution = self.__execution
        if execution is None:
            return True
        if execution.explain_results is not None:
            return False
        if not execution.summary:
            return True
        return execution.summary[-1]['kind'] == 'rows' and \
            not self.has_several_result_sets

    @property
    def has_several_result_sets(self):
        """Whether the last script returned more than one result set."""
        execution = self.__execution
        return execution is not None and sum(
            res['kind'] == 'rows' for res in execution.summary) > 1

    def __get_kept_result(self, execution_id, index):
        """Return the result of the last script, or None if not kept."""
        execution = self.__execution
        if execution is None or execution.execution_id != execution_id:
            return None
        return execution.results.get(index)

    def is_only_result_set(self, execution_id, index):
        """
        Return whether a result of the last script is the only one, and came
        last, so that is_result_editable() is about it.
        """
        return self.is_result_editable() and \
            self.__get_kept_result(execution_id, index) is not None and \
            index == len(self.__execution.summary) - 1

    def can_edit_result_set(self, execution_id, index, several=False):
        """
        Return whether changes to a result of the last script may be saved,
        if it is of a table that can be updated.

        Args:
            execution_id: id of the script
            index: index of the result
            several: whether that is allowed if there are several results
        """
        execution = self.__execution
        result = self.__get_kept_result(execution_id, index)
        # The rows may not be those of the table after a ROLLBACK, whether it
        # is from the toolbar or in the script. Nor may some be left out, as
        # they would be missed when deleting all.
        if result is None or not execution.is_current or \
                execution.summary[index]['rows_truncated'] or \
                any(res['command_tag'] in _TRANSACTION_END_TAGS
                    for res in execution.summary[index + 1:]):
            return False
        return several or self.is_only_result_set(execution_id, index)

    def set_editable_result(self, execution_id, index, editable):
        """
        Keep what is needed to save changes to a result of the last script,
        or None if it can't be edited.
        """
        execution = self.__execution
        # Another script may have been started since.
        if execution is not None and execution.execution_id == execution_id:
            execution.editable_results[index] = editable

    def get_editable_result(self, execution_id, index):
        """Return what set_editable_result() was given, or None."""
        execution = self.__execution
        if execution is None or execution.execution_id != execution_id:
            return None
        return execution.editable_results.get(index)

    def get_saved_keys(self, execution_id, index):
        """
        Return the dict in which the keys changed by saving a result of the
        last script are kept. It stays the same one for as long as the result
        is kept, even if the result is loaded again.
        """
        execution = self.__execution
        if execution is None or execution.execution_id != execution_id:
            return {}
        return execution.saved_keys.setdefault(index, {})

    def get_result_cursor(self, execution_id, index):
        """
        Return a new cursor on a result of the last script.

        Args:
            execution_id: id of the script
            index: index of the result

        Returns:
            None if the result is no longer kept, or never had rows.
        """
        execution = self.__execution
        if execution is None or execution.execution_id != execution_id or \
                index not in execution.results or not self.connected():
            return None

        cur = RetainedResultCursor(self.conn, execution.results[index])
        if self.use_binary_placeholder:
            register_binary_typecasters(cur, execution.bytea_as_hex)
        return cur

    @staticmethod
    def get_result_column_info(cur):
        """
        Return the columns of a cursor, as get_column_info() does for the
        last query.
        """
        columns = [desc.to_dict() for desc in cur.ordered_description()]
        for pos, col in enumerate(columns):
            col['pos'] = pos
        return columns

    def execute_async(self, query, params=None, formatted_exception_msg=True,
                      server_cursor=False, bytea_as_hex=False,
                      execution_id=None, max_result_sets=None,
                      row_limit=None):
        """
        This function executes the given query asynchronously and returns
        result.

        Args:
            query: SQL query to run.
            params: extra parameters to the function
            formatted_exception_msg: if True then function return the
            formatted exception message
            server_cursor: if True then use a server side cursor
            bytea_as_hex: if True, and the connection uses the binary
            placeholder, return bytea values as hex text instead
            execution_id: the id given to begin_execution() for this query
            max_result_sets: if not None, keep the results of a query with
            several statements: up to this many of them, or all if it is 0
            row_limit: if set, keep only this many rows of each result. Not
            used with a server cursor
        """
        self.__async_cursor = None
        self.__async_query_error = None

        status, cur = self.__cursor(scrollable=True,
                                    server_cursor=server_cursor)

        if not status:
            return False, str(cur)

        if self.use_binary_placeholder:
            # Apply the bytea display mode to this cursor, which may predate
            # the call, and to the connection, so that rows read back later
            # on it (e.g. after saving changes) are shown the same way.
            register_binary_typecasters(self.conn, bytea_as_hex)
            register_binary_typecasters(cur, bytea_as_hex)
            self.__async_bytea_as_hex = bytea_as_hex
        query_id = str(secrets.choice(range(1, 9999999)))

        encoding = self.python_encoding

        query = query.encode(encoding)
        self.__async_cursor = cur
        self.__async_query_id = query_id

        current_app.logger.log(
            25,
            "Execute (async) by {pga_user} on {db_user}@{db_host}/{db_name} "
            "#{server_id} - {conn_id} (Query-id: "
            "{query_id}):\n{query}".format(
                pga_user=current_user.username,
                db_user=self.conn.info.user,
                db_host=self.conn.info.host,
                db_name=self.conn.info.dbname,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                query=query.decode(encoding),
                query_id=query_id
            )
        )

        try:
            self.__notices = []
            self.__notifies = []
            self.execution_aborted = False
            if row_limit and not server_cursor:
                cur.execute_limited(query, params, row_limit)
            else:
                cur.execute(query, params)
            if max_result_sets is not None and not server_cursor:
                self.__keep_results(cur, execution_id, max_result_sets,
                                    bytea_as_hex)
        except psycopg.Error as pe:
            return self.__async_query_failed(
                pe, 'execute_async', formatted_exception_msg)

        return True, None

    def __async_query_failed(self, pe, method, formatted_exception_msg):
        errmsg = self._formatted_exception_msg(pe, formatted_exception_msg)
        current_app.logger.error(
            "Failed to execute query ({method}) for the server "
            "#{server_id} - {conn_id}(Query-id: {query_id}):\n"
            "Error Message:{errmsg}".format(
                method=method,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                errmsg=errmsg,
                query_id=self.__async_query_id
            )
        )
        self.__async_query_error = errmsg

        if self.conn and self.conn.closed or self.is_disconnected(pe):
            raise ConnectionLost(
                self.manager.sid,
                self.db,
                None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
            )

        return False, errmsg

    def execute_explain(self, statements, options, execution_id=None,
                        bytea_as_hex=False):
        """
        Get the plans of the statements of a script, one by one, for poll()
        and get_explain_results() to return.

        Without the ANALYZE option nothing is run or changed: statements that
        EXPLAIN gives no plan for are skipped. With it all of them are run.
        As when the script is run, they are undone if one fails, unless the
        script itself has ended the transaction before.

        Args:
            statements: from get_explain_statements()
            options: the options for EXPLAIN
            execution_id: the id given to begin_execution() for this script
            bytea_as_hex: see execute_async()
        """
        self.__async_cursor = None
        self.__async_query_error = None
        self.__async_query_id = str(secrets.choice(range(1, 9999999)))
        self.__notices = []
        self.__notifies = []
        self.execution_aborted = False
        execution = self.__execution
        # Another script may have been started since.
        if execution is None or execution.execution_id != execution_id:
            return False, None
        if self.use_binary_placeholder:
            register_binary_typecasters(self.conn, bytea_as_hex)
            self.__async_bytea_as_hex = bytea_as_hex

        run = _ExplainRun(self, execution, statements, options)
        try:
            self.__async_cursor = run.execute()
        except psycopg.Error as pe:
            self.__async_cursor = run.cursor
            execution.explain_error = run.get_position()
            return self.__async_query_failed(pe, 'execute_explain', True)

        execution.explain_results = run.results
        return True, None

    def __keep_results(self, cur, execution_id, max_result_sets,
                       bytea_as_hex):
        summary, results = cur.split_results(max_result_sets)
        execution = self.__execution
        # Another script may have been started since.
        if execution is not None and execution.execution_id == execution_id:
            execution.bytea_as_hex = bytea_as_hex
            execution.results = results
            execution.summary = summary

    def execute_void(self, query, params=None, formatted_exception_msg=False):
        """
        This function executes the given query with no result.

        Args:
            query: SQL query to run.
            params: extra parameters to the function
            formatted_exception_msg: if True then function return the
            formatted exception message
        """
        status, cur = self.__cursor()

        if not status:
            return False, str(cur)

        # A throwaway cursor this call creates and must close itself, as
        # opposed to one whose ownership passes to self.__async_cursor.
        throwaway = None

        # The cursor cached for the connection lasts only for the request
        # that created it, so when the toolbar's COMMIT or ROLLBACK arrives
        # in a request of its own, cur is a fresh plain cursor even though
        # the async cursor is still the server-side cursor of the query
        # before it. A transaction-control statement must displace that
        # cursor too, for the reason given below, and likewise the cursor
        # an earlier one put in its place, or a ROLLBACK after a COMMIT
        # would be reported as the COMMIT. #8991
        if isinstance(cur, AsyncDictServerCursor) or (
                _is_transaction_control(query) and (
                    isinstance(self.__async_cursor, AsyncDictServerCursor) or
                    (self.__async_cursor is not None and
                     self.__async_cursor is
                     self.__transaction_control_cursor))):
            # A named/server-side cursor's execute() always runs the query
            # as `DECLARE ... CURSOR FOR <query>`, which cannot express a
            # transaction-control statement such as BEGIN/COMMIT/ROLLBACK.
            # Run this one statement through a throwaway plain cursor
            # instead, leaving the cursor cached for the connection in
            # place for the next query to reuse. The connection's
            # cursor_factory is AsyncDictCursor, so the throwaway carries
            # ordered_description(), get_rowcount() and the rest of the
            # API poll() calls.
            cur = self.conn.cursor()

            if _is_transaction_control(query):
                # For a transaction-control statement the throwaway also
                # has to become the async cursor, because poll() and
                # status_message() report on that rather than on whatever
                # this call used: the cached server-side cursor still
                # describes the previous query and reports itself open, so
                # a following poll() would read straight past its "not cur
                # or cur.closed" guard and put that query's column metadata
                # and row count back over the "no result set" the
                # statement leaves behind.
                #
                # Anything else keeps the cached cursor as the async
                # cursor. A statement such as the SELECT pg_cancel_backend()
                # issued by cancel_transaction() has no business detaching
                # the cursor a result set is still being paged or
                # downloaded from.
                #
                # Ownership of the throwaway passes to the async cursor
                # here, so it must not be closed below: the following
                # poll() reads from it, and release_async_cursor() or the
                # next query replaces it.
                self.__async_cursor = cur
                self.__transaction_control_cursor = cur
                self.column_info = None
                self.row_count = 0
            else:
                throwaway = cur

        query_id = str(secrets.choice(range(1, 9999999)))

        current_app.logger.log(
            25,
            "Execute (void) by {pga_user} on "
            "{db_user}@{db_host}/{db_name} #{server_id} - "
            "{conn_id} (Query-id: {query_id}):\n{query}".format(
                pga_user=current_user.email,
                db_user=self.conn.info.user,
                db_host=self.conn.info.host,
                db_name=self.conn.info.dbname,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                query=query,
                query_id=query_id
            )
        )

        try:
            self.__internal_blocking_execute(cur, query, params)
        except psycopg.Error as pe:
            cur.close_cursor()
            if not self.connected():
                if self.auto_reconnect and not self.reconnecting:
                    return self.__attempt_execution_reconnect(
                        self.execute_void, query, params,
                        formatted_exception_msg
                    )
                raise ConnectionLost(
                    self.manager.sid,
                    self.db,
                    None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
                )
            errmsg = self._formatted_exception_msg(pe, formatted_exception_msg)
            current_app.logger.error(
                "Failed to execute query (execute_void) for the server "
                "#{server_id} - {conn_id}(Query-id: {query_id}):\n"
                "Error Message:{errmsg}".format(
                    server_id=self.manager.sid,
                    conn_id=self.conn_id,
                    errmsg=errmsg,
                    query_id=query_id
                )
            )
            return False, errmsg

        if throwaway is not None:
            throwaway.close_cursor()

        return True, None

    def __attempt_execution_reconnect(self, fn, *args, **kwargs):
        self.reconnecting = True
        setattr(g, self.ARGS_STR.format(
            self.manager.sid,
            self.conn_id.encode('utf-8')
        ), None)
        try:
            status, res = self.connect()
            if status:
                if fn:
                    status, res = fn(*args, **kwargs)
                    self.reconnecting = False
                return status, res
        except Exception as e:
            current_app.logger.exception(e)
            self.reconnecting = False

            current_app.logger.warning(
                "Failed to reconnect the database server "
                "(Server #{server_id}, Connection #{conn_id})".format(
                    server_id=self.manager.sid,
                    conn_id=self.conn_id
                )
            )
        self.reconnecting = False
        raise ConnectionLost(
            self.manager.sid,
            self.db,
            None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
        )

    def execute_2darray(self, query, params=None,
                        formatted_exception_msg=False, prepare=None):
        status, cur = self.__cursor()
        self.row_count = 0

        if not status:
            return False, str(cur)

        query_id = str(secrets.choice(range(1, 9999999)))
        current_app.logger.log(
            25,
            "Execute (2darray) by {pga_user} on "
            "{db_user}@{db_host}/{db_name} #{server_id} - "
            "{conn_id} (Query-id: {query_id}):\n{query}".format(
                pga_user=current_user.email,
                db_user=self.conn.info.user,
                db_host=self.conn.info.host,
                db_name=self.conn.info.dbname,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                query=query,
                query_id=query_id
            )
        )
        try:
            self.__internal_blocking_execute(
                cur, query, params, prepare=prepare
            )
        except psycopg.Error as pe:
            cur.close_cursor()
            if not self.connected() and self.auto_reconnect and \
                    not self.reconnecting:
                return self.__attempt_execution_reconnect(
                    self.execute_2darray, query, params,
                    formatted_exception_msg, prepare
                )
            errmsg = self._formatted_exception_msg(pe, formatted_exception_msg)
            current_app.logger.error(
                "Failed to execute query (execute_2darray) for the server "
                "#{server_id} - {conn_id} (Query-id: {query_id}):\n"
                "Error Message:{errmsg}".format(
                    server_id=self.manager.sid,
                    conn_id=self.conn_id,
                    errmsg=errmsg,
                    query_id=query_id
                )
            )
            return False, errmsg

        # Get Resultset Column Name, Type and size
        columns = cur.description and [
            desc.to_dict() for desc in cur.ordered_description()
        ] or []

        rows = []
        self.row_count = cur.get_rowcount()
        if cur.get_rowcount() > 0:
            rows = cur.fetchall()

        return True, {'columns': columns, 'rows': rows}

    def execute_dict(self, query, params=None, formatted_exception_msg=False):
        status, cur = self.__cursor()
        self.row_count = 0

        if not status:
            return False, str(cur)
        query_id = str(secrets.choice(range(1, 9999999)))
        current_app.logger.log(
            25,
            "Execute (dict) by {pga_user} on "
            "{db_user}@{db_host}/{db_name} #{server_id} - "
            "{conn_id} (Query-id: {query_id}):\n{query}".format(
                pga_user=current_user.email,
                db_user=self.conn.info.user,
                db_host=self.conn.info.host,
                db_name=self.conn.info.dbname,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                query=query,
                query_id=query_id
            )
        )
        try:
            self.__internal_blocking_execute(cur, query, params)
        except psycopg.Error as pe:
            cur.close_cursor()
            if not self.connected():
                if self.auto_reconnect and not self.reconnecting:
                    return self.__attempt_execution_reconnect(
                        self.execute_dict, query, params,
                        formatted_exception_msg
                    )
                raise ConnectionLost(
                    self.manager.sid,
                    self.db,
                    None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
                )
            errmsg = self._formatted_exception_msg(pe, formatted_exception_msg)
            current_app.logger.error(
                "Failed to execute query (execute_dict) for the server "
                "#{server_id}- {conn_id} (Query-id: {query_id}):\n"
                "Error Message:{errmsg}".format(
                    server_id=self.manager.sid,
                    conn_id=self.conn_id,
                    query_id=query_id,
                    errmsg=errmsg
                )
            )
            return False, errmsg

        # Get Resultset Column Name, Type and size
        columns = cur.description and [
            desc.to_dict() for desc in cur.ordered_description()
        ] or []

        rows = []
        self.row_count = cur.rowcount

        # If multiple queries are run, make sure to reach
        # the last query result
        while cur.nextset():
            pass  # This loop is empty

        if cur.get_rowcount() > 0:
            rows = cur.fetchall()

        return True, {'columns': columns, 'rows': rows}

    def describe_result_columns(self, query):
        """
        Describe the columns a query's result would have without running
        it. The query is sent to the server in a Parse message on the
        unnamed prepared statement, so it is only parsed, analysed and
        rewritten, and a Describe message then fetches the name, type OID
        and type modifier of each result column.

        This is only done on an idle synchronous connection that is not in
        a transaction block, since a query that fails to parse would abort
        an open transaction.

        Args:
            query: SQL query to describe.

        Returns:
            (True, [{'name', 'type_oid', 'typmod'}, ...]) on success, or
            (False, error message) otherwise.
        """
        not_idle = gettext(
            'The connection is not idle, so the query cannot be described.')
        if self.async_ or not self.connected():
            return False, not_idle

        current_app.logger.log(
            25,
            "Describe by {pga_user} on "
            "{db_user}@{db_host}/{db_name} #{server_id} - "
            "{conn_id}:\n{query}".format(
                pga_user=current_user.email,
                db_user=self.conn.info.user,
                db_host=self.conn.info.host,
                db_name=self.conn.info.dbname,
                server_id=self.manager.sid,
                conn_id=self.conn_id,
                query=query
            )
        )

        ok = psycopg.pq.ExecStatus.COMMAND_OK
        with self.conn.lock:
            # Checked under the lock, so that no other request can open a
            # transaction between the check and the Parse.
            if self.conn.info.transaction_status != \
                    psycopg.pq.TransactionStatus.IDLE:
                return False, not_idle
            pgconn = self.conn.pgconn
            try:
                res = pgconn.prepare(
                    b'', query.encode(self.python_encoding))
                if res.status == ok:
                    res = pgconn.describe_prepared(b'')
            except (psycopg.Error, UnicodeEncodeError) as e:
                return False, str(e)
            if res.status != ok:
                return False, (res.error_message or b'').decode(
                    self.python_encoding, 'replace').strip()

            return True, [{
                'name': res.fname(i).decode(self.python_encoding),
                'type_oid': res.ftype(i),
                'typmod': res.fmod(i)
            } for i in range(res.nfields)]

    def async_fetchmany_2darray(self, records=2000,
                                from_rownum=0, to_rownum=0,
                                formatted_exception_msg=False):
        """
        User should poll and check if status is ASYNC_OK before calling this
        function
        Args:
          records: no of records to fetch. use -1 to fetchall.
          formatted_exception_msg:
          for_download: if True, will fetch all records and reset the cursor

        Returns:

        """
        cur = self.__async_cursor
        if not cur:
            return False, self.CURSOR_NOT_FOUND

        if not self.conn:
            raise ConnectionLost(
                self.manager.sid,
                self.db,
                None if self.conn_id[0:3] == 'DB:' else self.conn_id[5:]
            )
        if self.conn.pgconn.is_busy():
            return False, gettext(
                "Asynchronous query execution/operation underway."
            )

        more_results = True
        while more_results:
            if cur.get_rowcount() > 0:
                result = []
                try:
                    if records == -1:
                        result = cur.fetchwindow(
                            from_rownum=0, to_rownum=cur.get_rowcount() - 1,
                            _tupples=True)
                    elif records is None:
                        result = cur.fetchwindow(from_rownum=from_rownum,
                                                 to_rownum=to_rownum,
                                                 _tupples=True)
                    else:
                        result = cur.fetchmany(records, _tupples=True)
                except psycopg.ProgrammingError:
                    result = None
            else:
                # User performed operation which dose not produce record/s as
                # result.
                # for eg. DDL operations.
                return True, None
            more_results = cur.nextset()

        return True, result

    def connected(self):
        if self.conn:
            if not self.conn.closed:
                return True
            self.conn = None
        return False

    def _decrypt_password(self, manager):
        """
        Decrypt password
        :param manager: Manager for get password.
        :return:
        """
        password = getattr(manager, 'password', None)
        if password:
            # Fetch Logged in User Details.
            user = User.query.filter_by(id=current_user.id).first()

            if user is None:
                return False, self.UNAUTHORIZED_REQUEST, password

            crypt_key_present, crypt_key = get_crypt_key()
            if not crypt_key_present:
                return False, crypt_key, password

            try:
                password = decrypt(password, crypt_key).decode()
            except DECRYPT_ERRORS as e:
                current_app.logger.warning(
                    'Ignoring the saved password of the server (#{0}) as it '
                    'could not be decrypted. Error: {1}'.format(
                        getattr(manager, 'sid', None), str(e)),
                    exc_info=True
                )
                # Recoverable: report success so reset() goes on and tries to
                # connect without the password (e.g. through a passfile).
                return True, '', None
        return True, '', password

    def reset(self):
        if self.conn and self.conn.closed:
            self.conn = None
        pg_conn = None
        manager = self.manager

        decrypted, return_value, password = self._decrypt_password(manager)
        if not decrypted:
            return False, return_value

        try:
            pg_conn, checked = self._open_physical_connection(
                password, self.db, manager.user,
                lambda connection_string: psycopg.connect(
                    connection_string, cursor_factory=DictCursor))
        except PermissionError as e:
            return False, str(e)
        except OAuthTokenError as exc:
            return False, self._token_error_message(
                exc, ' while resetting the connection')
        except psycopg.Error as e:
            if hasattr(e, 'pgerror'):
                msg = e.pgerror
            elif hasattr(e, 'message'):
                msg = e.message
            elif e.diag.message_detail:
                msg = e.diag.message_detail
            else:
                msg = str(e)

            current_app.logger.error(
                gettext(
                    """
Failed to reset the connection to the server due to following error:
{0}"""
                ).format(msg)
            )
            return False, msg

        pg_conn.notices = deque([], self.ASYNC_NOTICE_MAXLENGTH)

        def publish():
            self.conn = pg_conn
            self.__backend_pid = pg_conn.info.backend_pid
            self.__execution = None

        superseded = self._publish_unless_superseded(
            pg_conn, checked, publish)
        if superseded:
            return False, superseded

        return True, None

    def has_active_download(self):
        """
        Return True if a download still has rows to read, or has not started
        reading yet. One that was dropped without being read does not count.
        """
        # A generator loses its frame when it ends or is closed.
        downloads = [download() for download in list(self.__downloads)]
        return any(download is not None and download.gi_frame is not None
                   for download in downloads)

    def transaction_status(self):
        if self.conn and self.conn.info:
            return self.conn.info.transaction_status
        return None

    def async_query_error(self):
        return self.__async_query_error

    def ping(self):
        """
        Check if the connection is actually alive by executing a lightweight
        query.  Unlike connected(), which only inspects local state, this
        sends traffic to the server and will detect stale / half-open TCP
        connections that were silently dropped by firewalls or the OS while
        pgAdmin was idle.

        Returns True if alive, False otherwise.
        """
        if not self.connected():
            return False

        try:
            # Check the transaction status before executing the ping
            # query.  If a query is already in progress (ACTIVE) or we
            # are inside a transaction block (INTRANS / INERROR), running
            # SELECT 1 would fail or disrupt the ongoing operation.  In
            # those states the connection is evidently alive, so just
            # return True.
            #   0 = IDLE     — safe to send a query
            #   1 = ACTIVE   — command in progress, connection is alive
            #   2 = INTRANS  — in transaction block, connection is alive
            #   3 = INERROR  — in failed transaction, connection is alive
            if self.conn.info.transaction_status != 0:
                return True

            cur = self.conn.cursor()
            cur.execute("SELECT 1")
            cur.close()
            return True
        except Exception:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None
            return False

    def _release(self):
        # The cursor of the last asynchronous query holds every row it
        # fetched, so drop it with the connection; otherwise a Connection
        # object that outlives its release keeps the whole result set in
        # memory.
        cur = self.__async_cursor
        self.__async_cursor = None
        self.__execution = None

        try:
            if self.wasConnected:
                if self.conn:
                    if self.async_ == 0:
                        self.conn.close()
                    elif self.async_ == 1:
                        self._close_async()
                    self.conn = None
                self.password = None
                self.wasConnected = False
        finally:
            if cur is not None and not cur.closed:
                try:
                    cur.close_cursor()
                except Exception as e:
                    current_app.logger.warning(
                        'Failed to close the cursor of a released '
                        'connection: {0}'.format(str(e)))

    def _close_async(self):
        async def _close_conn(conn):
            if conn:
                await conn.close()
        asyncio.run(_close_conn(self.conn))

    def _wait(self, conn):
        pass  # This function is empty

    def _wait_timeout(self, conn, time):
        pass  # This function is empty

    def poll(self, formatted_exception_msg=False, no_result=False):
        cur = self.__async_cursor

        if self.conn and self.conn.info.transaction_status == 1:
            status = 3
        elif self.__async_query_error:
            return False, self.__async_query_error
        elif self.conn and self.conn.pgconn.error_message:
            return False, self.conn.pgconn.error_message
        else:
            status = 1

        if not cur or cur.closed:
            return False, self.CURSOR_NOT_FOUND

        result = None
        self.row_count = 0
        self.column_info = None

        current_app.logger.log(
            25,
            "Polling result for (Query-id: {query_id})".format(
                query_id=self.__async_query_id
            )
        )
        more_result = True
        while more_result:
            if self.conn:
                if cur.description is not None:
                    self.column_info = [desc.to_dict() for
                                        desc in cur.ordered_description()]

                    pos = 0
                    if self.column_info:
                        for col in self.column_info:
                            col['pos'] = pos
                            pos += 1
                else:
                    self.column_info = None
                self.row_count = cur.get_rowcount()
                if not no_result and cur.get_rowcount() > 0:
                    result = []
                    try:
                        result = cur.fetchall(_tupples=True)
                    except psycopg.ProgrammingError:
                        result = None
                    except psycopg.Error:
                        result = None
            more_result = cur.nextset()

        return status, result

    def status_message(self):
        """
        This function will return the status message returned by the last
        command executed on the server.
        """
        cur = self.__async_cursor
        if not cur:
            return self.CURSOR_NOT_FOUND

        current_app.logger.log(
            25,
            "Status message for (Query-id: {query_id})".format(
                query_id=self.__async_query_id
            )
        )

        return cur.statusmessage

    def rows_affected(self):
        """
        This function will return the no of rows affected by the last command
        executed on the server.
        """

        return self.row_count

    @property
    def async_bytea_as_hex(self):
        """Whether the last async query returned bytea values as hex."""
        return self.__async_bytea_as_hex

    @property
    def total_rows(self):
        if self.__async_cursor is None:
            return 0
        return self.__async_cursor.rowcount

    def get_column_info(self):
        """
        This function will returns list of columns for last async sql command
        executed on the server.
        """

        return self.column_info

    def cancel_transaction(self, conn_id, did=None):
        """
        This function is used to cancel the running transaction
        of the given connection id and database id using
        PostgreSQL's pg_cancel_backend.

        Args:
            conn_id: Connection id
            did: Database id (optional)
        """
        cancel_conn = self.manager.connection(did=did, conn_id=conn_id)
        query = """SELECT pg_cancel_backend({0});""".format(
            cancel_conn.__backend_pid)

        status = True
        msg = ''

        # Set beforehand, as there may be no statement to cancel right now,
        # but more of them to run.
        if cancel_conn.__execution is not None:
            cancel_conn.__execution.is_cancelled = True

        # A token method cancels with libpq's cancel request, which carries
        # only the backend's cancel key: no token is requested or sent to
        # cancel a query, even by a manager whose settings are stale and
        # being released (see Driver.connection_manager()). This holds
        # whichever connection cancels it: running pg_cancel_backend() on
        # this one could reconnect it, which requests a token.
        if self.manager.auth_method not in (None, '', AUTH_METHOD_PASSWORD):
            if cancel_conn.conn is None or cancel_conn.conn.closed:
                return False, gettext(
                    "Not connected to the database server.")
            try:
                cancel_conn.conn.cancel()
            except psycopg.Error as e:
                return False, str(e)
            cancel_conn.execution_aborted = True
            return True, ''

        # if backend pid is same then create a new connection
        # to cancel the query and release it.
        if cancel_conn.__backend_pid == self.__backend_pid:
            password = getattr(self.manager, 'password', None)
            if password:
                # Decrypting the password needs the logged-in user's key.
                # Logging out a session whose user is not authenticated,
                # such as a locked account, still releases its connections.
                if not current_user.is_authenticated:
                    return False, self.UNAUTHORIZED_REQUEST

                # Fetch Logged in User Details.
                user = User.query.filter_by(id=current_user.id).first()
                if user is None:
                    return False, self.UNAUTHORIZED_REQUEST

                if getattr(self.manager, 'pga_user', None) not in (
                        None, getattr(current_user, 'fs_uniquifier', None)):
                    # The saved password is encrypted with the key of the
                    # pgAdmin user the connection belongs to, which is not
                    # available when another user's request is cleaning up
                    # idle sessions, so connect without it rather than
                    # decrypt it with the wrong key.
                    password = None
                else:
                    crypt_key_present, crypt_key = get_crypt_key()
                    if not crypt_key_present:
                        return False, crypt_key
                    try:
                        password = decrypt(password, crypt_key).decode()
                    except DECRYPT_ERRORS as e:
                        current_app.logger.warning(
                            'Ignoring the saved password of the server '
                            '(#{0}) as it could not be decrypted. '
                            'Error: {1}'.format(self.manager.sid, str(e)),
                            exc_info=True
                        )
                        password = None

            try:
                pg_conn, _ = self._open_physical_connection(
                    password, self.db, self.manager.user,
                    lambda connection_string: psycopg.connect(
                        connection_string, cursor_factory=DictCursor))

                # Get the cursor and run the query
                cur = pg_conn.cursor()
                cur.execute(query)

                # Close the connection
                pg_conn.close()

            except PermissionError as e:
                status = False
                msg = str(e)
            except OAuthTokenError as exc:
                status = False
                msg = self._token_error_message(
                    exc, ' while cancelling the query')
            except psycopg.Error as e:
                status = False
                if hasattr(e, 'pgerror'):
                    msg = e.pgerror
                elif e.diag.message_detail:
                    msg = e.diag.message_detail
                else:
                    msg = str(e)
                return status, msg
        else:
            if self.connected():
                status, msg = self.execute_void(query)

                if status:
                    cancel_conn.execution_aborted = True
            else:
                status = False
                msg = gettext("Not connected to the database server.")

        return status, msg

    def messages(self):
        """
        Returns the list of the messages/notices send from the database server.
        """
        resp = []

        if self.__notices is not None:
            while self.__notices:
                resp.append(self.__notices.pop(0))

        if self.__notifies is None:
            return resp

        for notify in self.__notifies:
            if notify.payload is not None and notify.payload != '':
                notify_msg = gettext(
                    "Asynchronous notification \"{0}\" with payload \"{1}\" "
                    "received from server process with PID {2}\n"
                ).format(notify.channel, notify.payload, notify.pid)

            else:
                notify_msg = gettext(
                    "Asynchronous notification \"{0}\" received from "
                    "server process with PID {1}\n"
                ).format(notify.channel, notify.pid)
            resp.append(notify_msg)

        return resp

    def _formatted_exception_msg(self, exception_obj, formatted_msg):
        """
        This method is used to parse the psycopg.Error object and returns the
        formatted error message if flag is set to true else return
        normal error message.

        Args:
            exception_obj: exception object
            formatted_msg: if True then function return the formatted exception
            message

        """
        if hasattr(exception_obj, 'pgerror'):
            errmsg = exception_obj.pgerror
        elif hasattr(exception_obj, 'diag') and \
            hasattr(exception_obj.diag, 'message_detail') and\
                exception_obj.diag.message_detail is not None:
            errmsg = exception_obj.diag.message_primary + '\n' + \
                exception_obj.diag.message_detail
        else:
            errmsg = str(exception_obj)

        # if formatted_msg is false then return from the function
        if not formatted_msg:
            notices = self.get_notices()
            return errmsg if notices == '' else notices + '\n' + errmsg

        # Do not append if error starts with `ERROR:` as most pg related
        # error starts with `ERROR:`
        if not errmsg.startswith('ERROR:'):
            errmsg = gettext('ERROR:  ') + errmsg + ' \n\n'

        if exception_obj.diag.severity is not None \
                and exception_obj.diag.message_primary is not None:
            ex_diag_message = "{0}:  {1}".format(
                exception_obj.diag.severity,
                exception_obj.diag.message_primary
            )
            # If both errors are different then only append it
            if errmsg and ex_diag_message and \
                ex_diag_message.strip().strip('\n').lower() not in \
                    errmsg.strip().strip('\n').lower():
                errmsg += ex_diag_message
        elif exception_obj.diag.message_primary is not None:
            message_primary = exception_obj.diag.message_primary
            if message_primary.lower() not in errmsg.lower():
                errmsg += message_primary

        if exception_obj.diag.sqlstate is not None:
            if not errmsg.endswith('\n'):
                errmsg += '\n'
            errmsg += gettext('SQL state: ')
            errmsg += exception_obj.diag.sqlstate

        if exception_obj.diag.message_detail is not None and \
                'Detail:'.lower() not in errmsg.lower():
            if not errmsg.endswith('\n'):
                errmsg += '\n'
            errmsg += gettext('Detail: ')
            errmsg += exception_obj.diag.message_detail

        if exception_obj.diag.message_hint is not None and \
                'Hint:'.lower() not in errmsg.lower():
            if not errmsg.endswith('\n'):
                errmsg += '\n'
            errmsg += gettext('Hint: ')
            errmsg += exception_obj.diag.message_hint

        if exception_obj.diag.statement_position is not None and \
                'Character:'.lower() not in errmsg.lower():
            if not errmsg.endswith('\n'):
                errmsg += '\n'
            errmsg += gettext('Character: ')
            errmsg += exception_obj.diag.statement_position

        if exception_obj.diag.context is not None and \
                'Context:'.lower() not in errmsg.lower():
            if not errmsg.endswith('\n'):
                errmsg += '\n'
            errmsg += gettext('Context: ')
            errmsg += exception_obj.diag.context

        notices = self.get_notices()
        return errmsg if notices == '' else notices + '\n' + errmsg

    #####
    # As per issue reported on pgsycopg2 github repository link is shared below
    # conn.closed is not reliable enough to identify the disconnection from the
    # database server for some unknown reasons.
    #
    # (https://github.com/psycopg/psycopg2/issues/263)
    #
    # In order to resolve the issue, sqlalchamey follows the below logic to
    # identify the disconnection. It relies on exception message to identify
    # the error.
    #
    # Reference (MIT license):
    # https://github.com/zzzeek/sqlalchemy/blob/master/lib/sqlalchemy/dialects/postgresql/psycopg2.py
    #
    def is_disconnected(self, err):
        if self.conn and not self.conn.closed:
            # checks based on strings.  in the case that .closed
            # didn't cut it, fall back onto these.
            str_e = str(err).partition("\n")[0]
            for msg in [
                # these error messages from libpq: interfaces/libpq/fe-misc.c
                # and interfaces/libpq/fe-secure.c.
                'terminating connection',
                'closed the connection',
                'connection not open',
                'could not receive data from server',
                'could not send data to server',
                'connection already closed',
                'cursor already closed',
                # not sure where this path is originally from, it may
                # be obsolete.   It really says "losed", not "closed".
                'losed the connection unexpectedly',
                # these can occur in newer SSL
                'connection has been closed unexpectedly',
                'SSL SYSCALL error: Bad file descriptor',
                'SSL SYSCALL error: EOF detected',
                'terminating connection due to administrator command'
            ]:
                idx = str_e.find(msg)
                if idx >= 0 and '"' not in str_e[:idx]:
                    return True

            return False
        return True

    def check_notifies(self, n=None):
        """
        Check for the notify messages by polling the connection or after
        execute is there in notifies.
        """

        if n:
            if self.__notifies is None:
                self.__notifies = []
            self.__notifies.append(n)

    def get_notifies(self):
        """
        This function will returns list of notifies received from database
        server.
        """
        notifies = None
        # Convert list of Notify objects into list of Dict.
        if self.__notifies is not None and len(self.__notifies) > 0:
            notifies = [{'recorded_time': str(datetime.datetime.now()),
                         'channel': notify.channel,
                         'payload': notify.payload,
                         'pid': notify.pid
                         } for notify in self.__notifies
                        ]
            self.__notifies = None
        return notifies

    def get_notices(self, diag=None):
        """
        This function will returns the notices as string.
        :return:
        """
        notices = ''
        # Check for notices.
        if diag and hasattr(diag, 'message_primary'):
            if self.__notices is None:
                self.__notices = []
            self.__notices.append(f"{diag.severity}:"
                                  f"  {diag.message_primary}\n")

        if diag is None:
            while self.__notices:
                notices += self.__notices.pop(0)

        return notices

    def pq_encrypt_password_conn(self, password, user):
        """
        This function will return the encrypted password for database server
        :param password: password to be encrypted
        :param user: user of the database server
        :return:
        """
        enc_password = None
        if self.connected():
            status, enc_algorithm = \
                self.execute_scalar("SHOW password_encryption")
            if status:
                encoding = self.conn.info.encoding
                enc_password = self.conn.pgconn.encrypt_password(
                    password.encode(encoding), user.encode(encoding),
                    enc_algorithm.encode(encoding)
                ).decode()

        return enc_password

    def mogrify(self, query, parameters):
        """
        This function will return the sql query after parameters binding
        :param query: sql query before parameters (variables) binding
        :param parameters: query parameters / variables
        :return:
        """
        status, _ = self.__cursor()
        if not status:
            return None
        else:

            if parameters:
                with psycopg.ClientCursor(self.conn) as _cur:
                    return _cur.mogrify(query, parameters)
            else:
                return query

    @staticmethod
    def _restore_cursor_position(cur, pos):
        """
        Move the cursor back to pos, the index of the next row to fetch.
        :param cur: cursor object
        :param pos: position to restore
        """
        try:
            cur.scroll(pos, mode='absolute')
        except IndexError:
            # A client-side cursor that has read every row sits one past
            # the last row, which psycopg will not scroll to, so move to
            # the last row and read it to leave the cursor exhausted again.
            # Server-side cursors never raise here.
            if pos < 1:
                raise
            cur.scroll(pos - 1, mode='absolute')
            cur.fetchone()

    def download_binary_data(self, cur, params):
        """
        This function will return the binary data for the given query.
        :param cur: cursor object
        :param params: row/col params
        :return:
        """
        try:
            register_binary_data_typecasters(cur)
            row_pos = int(params['rowpos'])
            col_pos = int(params['colpos'])
            if row_pos < 0 or col_pos < 0:
                raise ValueError

            # Save the current cursor position
            saved_pos = cur.rownumber if cur.rownumber is not None else 0

            try:
                # Scroll to the requested row and fetch it
                cur.scroll(row_pos, mode='absolute')
                row = cur.fetchone()
            finally:
                # Always restore the cursor position
                self._restore_cursor_position(cur, saved_pos)

            if row is None or col_pos >= len(row):
                return internal_server_error(
                    errormsg=gettext('Requested cell is out of range.')
                )
            return row[col_pos]
        except (ValueError, IndexError, TypeError) as e:
            current_app.logger.error(e)
            return internal_server_error(
                errormsg='Invalid row/column position.'
            )
        finally:
            # Always restore the original typecasters
            # (works on connection or cursor)
            register_binary_typecasters(cur, self.__async_bytea_as_hex)
