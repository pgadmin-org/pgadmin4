##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Start executing the query in async mode."""

import pickle
import secrets
from threading import Thread
from flask import Response, current_app, copy_current_request_context
from flask_babel import gettext

from config import PG_DEFAULT_DRIVER
from pgadmin.tools.sqleditor.utils.apply_explain_plan_wrapper import \
    apply_explain_plan_wrapper_if_needed, get_explain_statements
from pgadmin.tools.sqleditor.utils.constant_definition import TX_STATUS_IDLE, \
    TX_STATUS_INERROR
from pgadmin.tools.sqleditor.utils.is_begin_required import is_begin_required
from pgadmin.tools.sqleditor.utils.query_tool_preferences import \
    get_display_bytea_as_hex, get_max_result_sets
from pgadmin.tools.sqleditor.utils.update_session_grid_transaction import \
    update_session_grid_transaction
from pgadmin.utils.ajax import make_json_response, internal_server_error
from pgadmin.utils.driver import get_driver, new_conn_id
from pgadmin.utils.exception import ConnectionLost, SSHTunnelConnectionLost,\
    CryptKeyMissing
from pgadmin.utils.constants import ERROR_MSG_TRANS_ID_NOT_FOUND


# What the toolbar's buttons to end the transaction send.
TOOLBAR_TRANSACTION_SQL = ('COMMIT;', 'ROLLBACK;')


class StartRunningQuery:

    def __init__(self, blueprint_object, logger):
        self.http_session = None
        self.blueprint_object = blueprint_object
        self.connection_id = None
        self.logger = logger

    def execute(self, sql, trans_id, http_session, connect=False):
        session_obj = StartRunningQuery.retrieve_session_information(
            http_session,
            trans_id
        )
        if isinstance(session_obj, Response):
            return session_obj

        # Remove any existing primary keys or has_oids in session_obj
        session_obj.pop('primary_keys', None)
        session_obj.pop('has_oids', None)
        session_obj.pop('oids', None)

        transaction_object = pickle.loads(session_obj['command_obj'])
        can_edit = False
        can_filter = False
        notifies = None
        status = -1
        result = None
        execution_id = None
        if transaction_object is not None and session_obj is not None:
            # set fetched row count to 0 as we are executing query again.
            transaction_object.update_fetched_row_cnt(0)
            self.__retrieve_connection_id(transaction_object)

            try:
                manager = get_driver(
                    PG_DEFAULT_DRIVER).connection_manager(
                    transaction_object.sid)
                conn = manager.connection(
                    did=transaction_object.did,
                    conn_id=self.connection_id,
                    auto_reconnect=False,
                    use_binary_placeholder=True,
                    array_to_string=True,
                    **({"database": transaction_object.dbname} if hasattr(
                        transaction_object,'dbname') else {}))
            except (ConnectionLost, SSHTunnelConnectionLost, CryptKeyMissing):
                raise
            except Exception as e:
                self.logger.error(e)
                return internal_server_error(errormsg=str(e))

            # Connect to the Server if not connected.
            if connect and not conn.connected():
                from pgadmin.tools.sqleditor.utils import \
                    query_tool_connection_check

                status, errmsg, _, _, _, response = \
                    query_tool_connection_check(trans_id)
                # This is required for asking user to enter password
                # when password is not saved for the server
                if response is not None:
                    return response
                # If the reconnect failed (e.g. the database no longer
                # exists, or the user the connection was changed to cannot
                # log in), show the error rather than running the query on
                # the dead connection, which would only report it as lost.
                if not status:
                    return make_json_response(
                        data={
                            'status': False, 'result': errmsg,
                            'can_edit': False, 'can_filter': False,
                            'notifies': None,
                        }
                    )
            explain_statements = None
            if get_max_result_sets() is not None:
                explain_statements = get_explain_statements(
                    manager, sql, conn.standard_conforming_strings)
            if explain_statements:
                effective_sql_statement = sql['sql']
            else:
                effective_sql_statement = \
                    apply_explain_plan_wrapper_if_needed(manager, sql)

            self.__execute_query(
                conn,
                session_obj,
                effective_sql_statement,
                trans_id,
                transaction_object,
                sql.get('explain_plan'),
                explain_statements,
            )

            execution_id = conn.execution_id
            can_edit = transaction_object.can_edit()
            can_filter = transaction_object.can_filter()

            # Get the notifies
            notifies = conn.get_notifies()
        else:
            status = False
            result = gettext(
                'Either transaction object or session object not found.')

        return make_json_response(
            data={
                'status': status, 'result': result,
                'can_edit': can_edit, 'can_filter': can_filter,
                'notifies': notifies,
                'execution_id': execution_id,
            }
        )

    def __retrieve_connection_id(self, trans_obj):
        conn_id = trans_obj.conn_id
        # The Query Tool and View/Edit Data both set conn_id when they
        # create the command. Should one arrive without it, open a new
        # connection under an id that cannot match a live entry.
        if conn_id is None:
            # Imported here, as the package imports this module.
            from pgadmin.tools.sqleditor import _CONN_ID_PREFIX
            conn_id = new_conn_id(_CONN_ID_PREFIX)
        self.connection_id = conn_id

    def __execute_query(self, conn, session_obj, sql, trans_id, trans_obj,
                        explain_plan=None, explain_statements=None):
        # on successful connection set the connection id to the
        # transaction object
        if hasattr(trans_obj, 'set_connection_id'):
            trans_obj.set_connection_id(self.connection_id)

        StartRunningQuery.save_transaction_in_session(session_obj,
                                                      trans_id, trans_obj)

        # Explain on just one of these is not from the toolbar, and must not
        # end the transaction.
        is_toolbar_transaction = \
            not explain_plan and sql in TOOLBAR_TRANSACTION_SQL

        if trans_obj.server_cursor and not is_toolbar_transaction:
            conn.release_async_cursor()

        if explain_statements:
            # Plans are read in a transaction that is undone, unless the
            # statements are run.
            begin_required = explain_plan.get('analyze') and \
                not trans_obj.auto_commit and \
                conn.transaction_status() == TX_STATUS_IDLE and \
                is_begin_required(sql)
        else:
            begin_required = \
                StartRunningQuery.is_begin_required_for_sql_query(
                    trans_obj, conn, sql)
        if begin_required:
            conn.execute_void("BEGIN;")

        is_rollback_req = StartRunningQuery.is_rollback_statement_required(
            trans_obj,
            conn)

        trans_obj.set_thread_native_id(None)

        # Read the preference here, in the request, rather than in the
        # query thread.
        bytea_as_hex = get_display_bytea_as_hex()

        # The results of the last script are freed now, not when the query
        # thread gets to it, so that a request made in between can't read
        # them as those of this one. They are kept when the toolbar is used
        # to end the transaction, which has no results to show instead.
        row_limit = trans_obj.get_limit()
        # A plan is never cut off.
        if row_limit <= 0 or explain_plan:
            row_limit = None
        if is_toolbar_transaction and conn.execution_id:
            conn.end_current_execution()
            max_result_sets = None
        else:
            conn.begin_execution(secrets.token_hex(8))
            max_result_sets = get_max_result_sets()
        execution_id = conn.execution_id

        @copy_current_request_context
        def asyn_exec_query(conn, sql, trans_obj, is_rollback_req,
                            app):
            # Execute sql asynchronously with params is None
            # and formatted_error is True.
            with app.app_context():
                try:
                    if trans_obj.server_cursor and is_toolbar_transaction:
                        conn.execute_void(sql)
                    elif explain_statements:
                        conn.execute_explain(
                            explain_statements, explain_plan,
                            execution_id=execution_id,
                            bytea_as_hex=bytea_as_hex)
                    else:
                        _, _ = conn.execute_async(
                            sql, server_cursor=trans_obj.server_cursor,
                            bytea_as_hex=bytea_as_hex,
                            execution_id=execution_id,
                            max_result_sets=max_result_sets,
                            row_limit=row_limit)
                        # If the transaction aborted for some reason and
                        # Auto RollBack is True then issue a rollback
                        # to cleanup.
                    if is_rollback_req:
                        conn.execute_void("ROLLBACK;")
                except Exception as e:
                    self.logger.error(e)
                    return internal_server_error(errormsg=str(e))

        _thread = QueryThread(target=asyn_exec_query,
                              args=(conn, sql, trans_obj, is_rollback_req,
                                    current_app._get_current_object())
                              )
        _thread.start()
        _native_id = _thread.native_id if hasattr(_thread, 'native_id'
                                                  ) else _thread.ident
        trans_obj.set_thread_native_id(_native_id)
        StartRunningQuery.save_transaction_in_session(session_obj,
                                                      trans_id, trans_obj)

    @staticmethod
    def is_begin_required_for_sql_query(trans_obj, conn, sql):
        # A server cursor needs a transaction to live in, but the toolbar's
        # COMMIT or ROLLBACK ends one rather than needing one: a BEGIN
        # ahead of it would only raise a warning when a transaction is
        # already open, and would leave its command tag, not the COMMIT's
        # or ROLLBACK's, as the message poll() reports. #8991
        return ((trans_obj.server_cursor and trans_obj.auto_commit and
                 sql not in ('COMMIT;', 'ROLLBACK;')) or (
            not trans_obj.auto_commit and
            conn.transaction_status() == TX_STATUS_IDLE and
            is_begin_required(sql)
        ))

    @staticmethod
    def is_rollback_statement_required(trans_obj, conn):
        return (
            conn.transaction_status() == TX_STATUS_INERROR and
            trans_obj.auto_rollback
        )

    @staticmethod
    def save_transaction_in_session(session, transaction_id, transaction):
        # As we changed the transaction object we need to
        # restore it and update the session variable.
        session['command_obj'] = pickle.dumps(transaction, -1)
        update_session_grid_transaction(transaction_id, session)

    @staticmethod
    def retrieve_session_information(http_session, transaction_id):
        if 'gridData' not in http_session:
            return make_json_response(
                success=0,
                errormsg=ERROR_MSG_TRANS_ID_NOT_FOUND,
                info='DATAGRID_TRANSACTION_REQUIRED', status=404
            )
        grid_data = http_session['gridData']
        # Return from the function if transaction id not found
        if str(transaction_id) not in grid_data:
            return make_json_response(
                success=0,
                errormsg=ERROR_MSG_TRANS_ID_NOT_FOUND,
                info='DATAGRID_TRANSACTION_REQUIRED',
                status=404
            )
        # Fetch the object for the specified transaction id.
        # Use pickle.loads function to get the command object
        return grid_data[str(transaction_id)]


class QueryThread(Thread):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.app = current_app._get_current_object()

    def run(self):
        with self.app.app_context():
            super().run()
