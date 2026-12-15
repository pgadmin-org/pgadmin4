##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import uuid

from flask import current_app

from .registry import DriverRegistry


def get_driver(_type, app=None):

    if app is not None:
        DriverRegistry.load_modules(app)

    return DriverRegistry.get(_type)


def new_conn_id(prefix):
    """
    Return a new id for a connection manager entry.

    Each tool passes its own prefix, so its ids cannot match another
    tool's, or a numeric id held in the connection manager. The suffix is
    a UUID4 in hex, so two connections of the same tool cannot pick the
    same id either. A matching id would make the manager hand back the
    existing connection, which may be on another database.
    """
    return prefix + uuid.uuid4().hex


def release_conn_by_id(manager, conn_id, did=None):
    """
    Release the connection registered under conn_id, if there is one.

    An id that is not registered is left alone. Looking it up with
    manager.connection() would create an entry for it. A registered entry
    is released whether or not it is still connected, and active work on a
    connected entry is cancelled first. The release is by connection id
    alone: a database id would also drop that database's info, which other
    connections still use, and would release nothing when the database was
    opened by name.
    """
    if conn_id is None:
        return
    conn = manager.connection_by_id(conn_id)
    if conn is None:
        return
    if conn.connected():
        conn.cancel_transaction(conn_id, did)
    manager.release(conn_id=conn_id)


def init_app(app):
    drivers = dict()

    setattr(app, '_pgadmin_server_drivers', drivers)
    DriverRegistry.load_modules(app)

    return drivers


def ping():
    for type in DriverRegistry._registry:
        DriverRegistry._objects[type].gc_timeout()
