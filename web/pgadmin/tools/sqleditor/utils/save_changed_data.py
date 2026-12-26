##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

from flask import render_template
from flask_babel import gettext
from collections import OrderedDict

from pgadmin.tools.sqleditor.utils.constant_definition import TX_STATUS_IDLE
from pgadmin.utils.exception import ExecuteError

ignore_type_cast_list = ['character', 'character[]', 'bit', 'bit[]']


def _writable_columns(data, columns_info):
    """
    Return only the entries of data that can be written by an INSERT or
    UPDATE: columns known to the result set that are editable and are not
    generated.
    """
    return {
        k: v for k, v in data.items()
        if k in columns_info and
        columns_info[k].get('is_editable', True) and
        not columns_info[k].get('is_generated', False)
    }


def _has_update_rules(conn, command_obj):
    """
    True if the table being updated has a rule on UPDATE (other than a
    view's own _RETURN rule). For a view that is its base table, which the
    UPDATE is rewritten onto. An UPDATE ... RETURNING is rejected by
    PostgreSQL on a table with such a rule unless the rule is unconditional
    and has a RETURNING list, so the save can't ask for the saved row.

    If the check itself fails, play it safe and report that there are rules.
    It runs in a savepoint of its own: a failed statement would otherwise
    leave the save's transaction aborted for the UPDATE that follows.
    """
    query = (
        "SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_rewrite r "
        "JOIN pg_catalog.pg_class c ON c.oid = r.ev_class "
        "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
        "WHERE {} AND r.ev_type = '2' AND r.rulename <> '_RETURN')"
    )
    if _is_view_command(command_obj):
        base_oid = getattr(command_obj, '_base_oid', None)
        if base_oid is None:
            return True
        query = query.format("c.oid = %(oid)s::oid")
        params = {'oid': base_oid}
    else:
        query = query.format("n.nspname = %(nsp)s AND c.relname = %(rel)s")
        params = {'nsp': command_obj.nsp_name,
                  'rel': command_obj.object_name}

    savepoint = 'save_data_rules'
    status, _ = conn.execute_void('SAVEPOINT {};'.format(savepoint))
    if not status:
        return True

    status, res = conn.execute_scalar(query, params)
    if not status:
        conn.execute_void('ROLLBACK TO SAVEPOINT {};'.format(savepoint))
    conn.execute_void('RELEASE SAVEPOINT {};'.format(savepoint))
    return not status or bool(res)


def _is_view_command(command_obj):
    """
    True for a ViewCommand/MViewCommand target, matched by object_type
    rather than isinstance() to avoid a circular import with
    pgadmin.tools.sqleditor.command (which imports this module at load
    time). A table's own real PRIMARY KEY constraint already guarantees
    the safety nets below can't trigger for it, so they're scoped to
    views only.
    """
    return getattr(command_obj, 'object_type', None) in ('view', 'mview')


def save_changed_data(changed_data, columns_info, conn, command_obj,
                      client_primary_key, auto_commit=True,
                      result_set=None, result_cursor=None):
    """
    This function is used to save the data into the database.
    Depending on condition it will either update or insert the
    new row into the database.

    Args:
        changed_data: Contains data to be saved
        command_obj: The transaction object (command_obj or trans_obj)
        conn: The connection object
        columns_info: session_obj['columns_info']
        client_primary_key: session_obj['client_primary_key']
        auto_commit: If the changes should be committed automatically.
        result_set: The EditableResultSet the changes are to, if it is one
        of the results of a script.
        result_cursor: A cursor on that result.
    """
    status = False
    res = None
    query_results = []
    operations = ('added', 'updated', 'deleted')
    list_of_sql = {}
    _rowid = None
    # Whether to refuse a change if it is not to the rows it is meant for.
    # With a single result this is only done for views.
    check_rows = _is_view_command(command_obj) or (
        result_set is not None and not result_set.is_only_result)
    rows_to_delete = []
    updated_rows = {}
    added_rows = []

    # Row insertion through a view is not supported. The grid disables
    # "Add row" and "Paste" when the backend reports can_insert as false
    # (ViewCommand.can_insert()), but a request can still be crafted by
    # hand, so reject the whole save here rather than silently dropping
    # just the added rows.
    if _is_view_command(command_obj) and changed_data.get('added'):
        return (
            False,
            gettext(
                'Inserting new rows into a view is not currently '
                'supported.'
            ),
            [],
            None
        )

    pgadmin_alias = {
        col_name: col_info['pgadmin_alias']
        for col_name, col_info in columns_info.items()
    }

    is_savepoint = False
    # Start the transaction if the session is idle
    if conn.transaction_status() == TX_STATUS_IDLE:
        sql = 'BEGIN;'
    else:
        sql = 'SAVEPOINT save_data;'
        is_savepoint = True

    status, res = execute_void_wrapper(conn, sql, query_results)
    if not status:
        return status, res, query_results, None

    # Iterate total number of records to be updated/inserted
    for of_type in changed_data:
        # No need to go further if its not add/update/delete operation
        if of_type not in operations:
            continue
        # if no data to be save then continue
        if len(changed_data[of_type]) < 1:
            continue

        column_type = {}
        column_data = {}
        type_cast_required = {}
        for each_col in columns_info:
            if (
                columns_info[each_col]['not_null'] and
                not columns_info[each_col]['has_default_val']
            ):
                column_data[each_col] = None
                column_type[each_col] = \
                    columns_info[each_col]['type_name']
            else:
                column_type[each_col] = \
                    columns_info[each_col]['type_name']

            type_cast_required[each_col] = \
                True if column_type[each_col] not in ignore_type_cast_list \
                else False

        # For newly added rows
        if of_type == 'added':
            # Python dict does not honour the inserted item order
            # So to insert data in the order, we need to make ordered
            # list of added index We don't need this mechanism in
            # updated/deleted rows as it does not matter in
            # those operations
            added_index = OrderedDict(
                sorted(
                    changed_data['added_index'].items(),
                    key=lambda x: int(x[0])
                )
            )
            list_of_sql[of_type] = []

            # When new rows are added, only changed columns data is
            # sent from client side. But if column is not_null and has
            # no_default_value, set column to blank, instead
            # of not null which is set by default.
            column_data = {}
            pk_names, primary_keys = command_obj.get_primary_keys()

            for each_row in added_index:
                # Get the row index to match with the added rows
                # dict key
                tmp_row_index = added_index[each_row]
                data = changed_data[of_type][tmp_row_index]['data']
                # Remove our unique tracking key
                data.pop(client_primary_key, None)
                data.pop('is_row_copied', None)

                # Remove oid col
                if command_obj.has_oids():
                    data.pop('oid', None)

                # Drop any column the client included that isn't a real
                # editable column of the underlying table (e.g.
                # `first_name || ' ' || last_name as the_name`). Keys not
                # known to the result set are dropped too. Without this
                # guard the rendered INSERT references a non-existent
                # column and Postgres rejects the row. Issue #9939.
                # Also remove generated columns (GENERATED ALWAYS AS) as they
                # cannot be inserted - PostgreSQL auto-computes their values.
                data = _writable_columns(data, columns_info)

                # Update columns value with columns having
                # not_null=False and has no default value
                column_data.update(data)
                use_default = False
                if not column_data:
                    for each_col in columns_info:
                        if columns_info[each_col]['has_default_val']:
                            column_data[each_col] = 'set_default'
                            use_default = True

                sql = render_template(
                    "/".join([command_obj.sql_path, 'insert.sql']),
                    data_to_be_saved=column_data,
                    pgadmin_alias=pgadmin_alias,
                    primary_keys=None,
                    object_name=command_obj.object_name,
                    nsp_name=command_obj.nsp_name,
                    data_type=column_type,
                    pk_names=pk_names,
                    has_oids=command_obj.has_oids(),
                    type_cast_required=type_cast_required,
                    use_default=use_default
                )

                select_sql = render_template(
                    "/".join([command_obj.sql_path, 'select.sql']),
                    object_name=command_obj.object_name,
                    nsp_name=command_obj.nsp_name,
                    pgadmin_alias=pgadmin_alias,
                    primary_keys=primary_keys,
                    has_oids=command_obj.has_oids()
                )

                list_of_sql[of_type].append({
                    'sql': sql, 'data': data,
                    'client_row': tmp_row_index,
                    'select_sql': select_sql,
                    'row_id': data.get(client_primary_key)
                })
                # Reset column data
                column_data = {}

        # For updated rows
        elif of_type == 'updated':
            list_of_sql[of_type] = []

            # The server can change a row beyond the columns that were
            # edited: it recalculates generated columns, and triggers can
            # set any column. Ask the UPDATE to return the row as saved, for
            # the grid to show. Only the columns of the result set are
            # returned, so the user can already read them, and only real
            # (editable) table columns are listed: aliased or repeated
            # columns don't match a column name in the table. Issue #9598.
            returning_cols = [
                col_name for col_name, col_info in columns_info.items()
                if col_info.get('is_editable', True) and
                col_info.get('display_name', col_name) == col_name
            ]
            # Without a rule that allows it, RETURNING would make the UPDATE
            # fail: keep to the generated columns, as before.
            if returning_cols and changed_data[of_type] and \
                    _has_update_rules(conn, command_obj):
                returning_cols = [
                    col_name for col_name in returning_cols
                    if columns_info[col_name].get('is_generated', False)
                ]

            for each_row in changed_data[of_type]:
                data = changed_data[of_type][each_row]['data']
                row_primary_keys = changed_data[of_type][each_row][
                    'primary_keys']

                # Drop any column the client included that isn't a real
                # editable column of the underlying table (e.g.
                # `first_name || ' ' || last_name as the_name`), matching
                # the insert path above. The frontend already marks such
                # columns as non-editable (shown with a lock icon), but
                # still includes them in the changed data. Without this
                # guard the rendered UPDATE references a non-existent
                # column and Postgres rejects it. Issue #10103.
                # Also remove generated columns (GENERATED ALWAYS AS) as
                # they cannot be updated - PostgreSQL auto-computes their
                # values.
                data = _writable_columns(data, columns_info)

                # Nothing left to update if only generated or non-editable
                # columns were changed.
                if not data:
                    continue

                pk_escaped = {
                    pk: pk_val.replace('%', '%%') if hasattr(
                        pk_val, 'replace') else pk_val
                    for pk, pk_val in row_primary_keys.items()
                }

                sql = render_template(
                    "/".join([command_obj.sql_path, 'update.sql']),
                    data_to_be_saved=data,
                    pgadmin_alias=pgadmin_alias,
                    primary_keys=pk_escaped,
                    object_name=command_obj.object_name,
                    nsp_name=command_obj.nsp_name,
                    data_type=column_type,
                    type_cast_required=type_cast_required,
                    returning_cols=returning_cols,
                    conn=conn
                )

                list_of_sql[of_type].append({
                    'sql': sql,
                    'data': data,
                    'client_row': each_row,
                    'returning_cols': bool(returning_cols),
                    'row_id': data.get(client_primary_key),
                    # A single UPDATE statement is rendered per row here,
                    # so exactly one base row should ever be affected.
                    'expected_rows': 1
                })

        # For deleted rows
        elif of_type == 'deleted':
            delete_all = changed_data.get('delete_all', False)
            list_of_sql[of_type] = []
            _, primary_keys = command_obj.get_primary_keys()
            keys = list(primary_keys.keys())
            no_of_keys = len(keys)
            if result_set is not None:
                rows_to_delete = result_set.get_rows_to_delete(
                    changed_data[of_type].values(),
                    result_cursor if delete_all else None)
            elif delete_all:
                # for delete all, we'll need all the row primary key
                # values.
                status, result = \
                    conn.async_fetchmany_2darray(records=-1)

                if not status:
                    raise ExecuteError(result)

                columns_info = conn.get_column_info()

                rows_to_delete = [
                    dict([
                        (col['name'], r[col['pos']])
                        for col in filter(lambda c: c['name'] in keys,
                                          changed_data['columns'])
                    ])
                    for r in result
                ]
            else:
                rows_to_delete = [
                    r for _, r in changed_data[of_type].items()
                ]

            # A table gets a single DELETE covering every row in
            # rows_to_delete. A view gets one DELETE per row, each
            # expected to affect exactly one base row (as with UPDATE):
            # a batched count can still match when one selected row has
            # vanished and an unselected row shares another's key, which
            # would delete the wrong row without any error.
            if _is_view_command(command_obj):
                delete_batches = [[r] for r in rows_to_delete]
            else:
                delete_batches = [rows_to_delete]

            for batch in delete_batches:
                sql = render_template(
                    "/".join([command_obj.sql_path, 'delete.sql']),
                    data=batch,
                    primary_key_labels=keys,
                    no_of_keys=no_of_keys,
                    object_name=command_obj.object_name,
                    nsp_name=command_obj.nsp_name,
                    conn=conn
                )
                list_of_sql[of_type].append({
                    'sql': sql, 'data': {},
                    'expected_rows': len(batch)
                })

    def failure_handle(res, row_id):
        mogrified_sql = conn.mogrify(item['sql'], item['data'])
        mogrified_sql = mogrified_sql if mogrified_sql is not None \
            else item['sql']
        query_results.append({
            'status': False,
            'result': res,
            'sql': mogrified_sql,
            'rows_affected': 0,
            'row_added': None
        })

        if is_savepoint:
            sql = 'ROLLBACK TO SAVEPOINT save_data;'
            msg = 'A ROLLBACK was done for the save operation only. ' \
                  'The active transaction is not affected.'
        else:
            sql = 'ROLLBACK;'
            msg = 'A ROLLBACK was done for the save transaction.'

        rollback_status, rollback_result = \
            execute_void_wrapper(conn, sql, query_results)
        if not rollback_status:
            return rollback_status, rollback_result, query_results, None

        # If we roll backed every thing then update the
        # message for each sql query.
        for query in query_results:
            if query['status']:
                query['result'] = msg

        return False, res, query_results, row_id

    for opr, sqls in list_of_sql.items():
        for item in sqls:
            if item['sql']:
                item['data'] = {
                    pgadmin_alias[k] if k in pgadmin_alias else k: v
                    for k, v in item['data'].items()
                }

                row_added = None
                # Check if we need result data (INSERT with select_sql or
                # UPDATE returning the saved row)
                needs_result = (
                    ('select_sql' in item and item['select_sql']) or
                    item.get('returning_cols', False)
                )

                # execute_void() never updates the connection's tracked
                # row count (see Connection.execute_void/row_count), so
                # the rows-affected safety net below - which needs the
                # true count for this exact UPDATE/DELETE - has to go
                # through execute_dict() instead for a view's save. It's
                # otherwise equivalent for a statement with no RETURNING
                # clause: no columns come back, so no fetchall() is
                # attempted, only cur.rowcount is captured.
                needs_rows_affected = (
                    check_rows and opr in ('updated', 'deleted')
                )

                try:
                    # Fetch oids/primary keys or complete row, or the
                    # true rows-affected count for a view's UPDATE/DELETE
                    if needs_result or needs_rows_affected:
                        status, res = conn.execute_dict(
                            item['sql'], item['data'])
                    else:
                        status, res = conn.execute_void(
                            item['sql'], item['data'])
                except Exception:
                    failure_handle(res, item.get('row_id', 0))
                    raise

                if not status:
                    return failure_handle(res, item.get('row_id', 0))

                # For INSERT: use RETURNING to get PKs, then SELECT full row
                if 'select_sql' in item:
                    params = {
                        pgadmin_alias[k] if k in pgadmin_alias else k: v
                        for k, v in res['rows'][0].items()
                    }
                    status, sel_res = conn.execute_dict(
                        item['select_sql'], params)

                    if not status:
                        return failure_handle(sel_res, item.get('row_id', 0))

                    if 'rows' in sel_res and len(sel_res['rows']) > 0:
                        row_added = {
                            item['client_row']: sel_res['rows'][0]}
                        added_rows.append(sel_res['rows'][0])
                # For UPDATE returning the saved row: use result directly
                elif item.get('returning_cols', False):
                    if 'rows' in res and len(res['rows']) > 0:
                        row_added = {
                            item['client_row']: res['rows'][0]}
                        updated_rows.update(row_added)

                rows_affected = conn.rows_affected()

                # Safety net for views, and for tables if there are several
                # result sets. A table is protected by a real PRIMARY KEY
                # constraint, but the row may be gone or have another key
                # by now. A view's apparent primary key is
                # only as reliable as its column names, and a renamed/
                # aliased column that happens to share a name with the
                # base table's real PK (e.g. `SELECT legacy AS id, id AS
                # realid FROM t`) can pass can_edit()'s name-only check
                # while not actually identifying a single base row. Refuse
                # to let such a change stand rather than silently
                # rewriting more rows than intended.
                expected_rows = item.get('expected_rows', 1)
                if needs_rows_affected and rows_affected != expected_rows:
                    if not _is_view_command(command_obj):
                        msg = gettext(
                            'This change was not applied: it would have '
                            'affected %(actual)s row(s) of the table '
                            'instead of the %(expected)s expected. The '
                            'row(s) may have been changed or deleted since '
                            'the query was run; run it again and retry.'
                        )
                    elif rows_affected > expected_rows:
                        msg = gettext(
                            'This change was not applied: it would have '
                            'affected %(actual)s row(s) in the '
                            'underlying table instead of the %(expected)s '
                            'expected. The view\'s apparent primary key '
                            'does not uniquely identify the affected '
                            'row(s).'
                        )
                    else:
                        # Fewer rows than expected: the target row(s)
                        # have gone, changed key, or are no longer
                        # visible through the view (its WHERE clause,
                        # row-level security, or another session).
                        msg = gettext(
                            'This change was not applied: it would have '
                            'affected %(actual)s row(s) in the '
                            'underlying table instead of the %(expected)s '
                            'expected. The row(s) may have been changed '
                            'or deleted by another session, or may no '
                            'longer be visible through the view; refresh '
                            'the data and try again.'
                        )
                    return failure_handle(
                        msg % {
                            'actual': rows_affected,
                            'expected': expected_rows
                        },
                        item.get('row_id', 0)
                    )

                if needs_rows_affected:
                    # execute_dict() was only used here to get an accurate
                    # rows_affected; restore the plain execute_void()-style
                    # result shape (None) so downstream reporting of a
                    # successful update/delete is unchanged.
                    res = None

                mogrified_sql = conn.mogrify(item['sql'], item['data'])
                mogrified_sql = mogrified_sql if mogrified_sql is not None \
                    else item['sql']
                # store the result of each query in dictionary
                query_results.append({
                    'status': status,
                    'result': None if row_added else res,
                    'sql': mogrified_sql,
                    'rows_affected': rows_affected,
                    'row_added': row_added
                })

    # Commit the transaction if no error is found & autocommit is activated
    if auto_commit:
        sql = 'COMMIT;'
        status, res = execute_void_wrapper(conn, sql, query_results)
        if not status:
            return status, res, query_results, None

    if result_set is not None:
        result_set.add_saved(
            changed_data, rows_to_delete, updated_rows, added_rows)
    return status, res, query_results, _rowid


def execute_void_wrapper(conn, sql, query_results):
    """
    Executes a sql query with no return and adds it to query_results
    :param sql: Sql query
    :param query_results: A list of query results in the save operation
    :return: status, result
    """
    status, res = conn.execute_void(sql)
    if status:
        query_results.append({
            'status': status,
            'result': res,
            'sql': sql, 'rows_affected': 0,
            'row_added': None
        })
    return status, res
