##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Apply Explain plan wrapper to sql object."""
from flask import render_template

from pgadmin.tools.sqleditor.utils.split_statements import \
    is_explainable, split_statements
from pgadmin.utils.compile_template_name import compile_template_name


def apply_explain_plan_wrapper_if_needed(manager, sql):
    if 'explain_plan' in sql and sql['explain_plan']:
        explain_plan = sql['explain_plan']
        ver = manager.version if manager.version is not None else 0
        template_path = compile_template_name(
            'sqleditor/sql',
            'explain_plan.sql',
            ver
        )
        return render_template(template_path, sql=sql['sql'], **explain_plan)
    else:
        return sql['sql']


def get_explain_statements(manager, sql, standard_strings=True):
    """
    Return the statements of a script whose plans were asked for, if they
    have to be run one by one. EXPLAIN takes a single statement, so with it
    in front of a script the others would be run.

    Args:
        manager: the server manager
        sql: the script and the options for EXPLAIN
        standard_strings: see split_statements()

    Returns:
        None if no plan was asked for, or if the script is just one
        statement that EXPLAIN can be used on. Otherwise a list with what
        split_statements() returns, and for each statement:
        * explainable - whether EXPLAIN gives a plan for it.
        * query - the statement, after EXPLAIN if that is used on it.
        * prefix_length - the length of that EXPLAIN.
    """
    if not sql.get('explain_plan'):
        return None

    statements = split_statements(sql['sql'], standard_strings)
    for statement in statements:
        query = statement['sql']
        statement['explainable'] = is_explainable(statement['words'])
        if statement['explainable']:
            query = apply_explain_plan_wrapper_if_needed(
                manager, {**sql, 'sql': query})
        statement['query'] = query
        statement['prefix_length'] = len(query) - len(statement['sql'])

    if len(statements) == 1 and statements[0]['explainable']:
        return None
    return statements or None


def get_explain_query_length(query_obj):
    """
    This method returns query length if it is explain query.

    Args:
        query_obj: sql query
    """
    try:
        query = query_obj.query.decode()
    except Exception:
        try:
            query = query_obj.query.decode('UTF-8')
        except Exception:
            query = query_obj.query.decode('UTF-8', errors='replace')
    if query.startswith("EXPLAIN"):
        return len(query)
    else:
        return 0
