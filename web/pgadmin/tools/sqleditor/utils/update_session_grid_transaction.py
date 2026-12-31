##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Update session with gridData."""
import pickle

from flask import session


def update_session_grid_transaction(trans_id, data):
    """
    Save the changed data of a tab in the session.

    Nothing is saved if the tab was closed, or initialised again with a new
    connection, after the request read the data: that would bring back a
    connection which has been released, and lose track of the new one. This
    covers requests to the same process. Changes made by another one are
    merged when the session is written, see pgadmin/utils/session.py.

    :param trans_id: Transaction id of the tab
    :param data: What the session stored for the tab, with the changes
    """
    grid_data = session.get('gridData', {})
    stored = grid_data.get(str(trans_id))
    if stored is None:
        return
    # Usually this is the same object, which was changed in place. Do not
    # store it again, as another thread may just have replaced it.
    if stored is not data:
        if _conn_id(stored) != _conn_id(data):
            return
        grid_data[str(trans_id)] = data
    # Mark the session as changed.
    session['gridData'] = grid_data


def _conn_id(data):
    """Return the connection id of the command stored for a tab."""
    return pickle.loads(data['command_obj']).conn_id
