##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Centralized server access-checking utilities for data isolation.

In server mode, multiple users share the same pgAdmin instance. These
helpers enforce that users can only access servers they own or that
have been shared (Server.shared=True).

For OAuth2 users whose provider sets OAUTH2_SERVER_GROUP_CLAIM, shared
servers owned by other users are further restricted to those in a server
group whose name was granted by the claim at login.
"""

from sqlalchemy import and_, or_, case, func, literal
from flask import session, has_request_context
from flask_security import current_user

from pgadmin.model import db, Server, ServerGroup
from pgadmin.utils.constants import OAUTH2
import config


def _oauth2_server_group_claims():
    """Return the server group names granted to the current user by their
    OAuth2 server group claim, or None if no such restriction applies.

    The list is resolved at login (see OAuth2Authentication.login) and is
    only set when the provider configures OAUTH2_SERVER_GROUP_CLAIM.
    """
    if not has_request_context() or \
            getattr(current_user, 'auth_source', None) != OAUTH2:
        return None

    groups = session.get('oauth2_server_group_claims')
    return groups if isinstance(groups, list) else None


def _shared_server_condition():
    """Condition for shared servers the current user may access.

    Combine with ``Server.user_id == current_user.id``; servers the user
    owns are never restricted by the claim.
    """
    claim_groups = _oauth2_server_group_claims()
    if claim_groups is None:
        return Server.shared

    granted_groups = (
        db.session.query(ServerGroup.id)
        .filter(ServerGroup.name.in_(claim_groups))
    )
    return and_(Server.shared, Server.servergroup_id.in_(granted_groups))


def get_server(sid, only_owned=False):
    """Fetch a server by ID, verifying the current user has access.

    Args:
        sid: Server ID.
        only_owned: If True, only return servers owned by the current
            user. Use this for write operations (change_password,
            clear_saved_password, etc.) that must not mutate another
            user's server record via shared access.

    Returns the server if:
    - Desktop mode (single user, no isolation needed), OR
    - The user owns it, OR
    - The server is shared AND only_owned is False.

    Returns None otherwise (caller should return HTTP 410 Gone, in
    line with the rest of the server views — see e.g.
    web/pgadmin/browser/server_groups/servers/__init__.py).

    The Administrator role does not grant access to other users'
    private servers — admins are subject to the same data isolation
    as regular users. To make a server admin-visible, share it
    (Server.shared=True).

    Note: In pgAdmin, Server.shared=True means the server is visible
    to all authenticated users. SharedServer records are created
    lazily for per-user customization, not for access control.
    """
    if not config.SERVER_MODE:
        return Server.query.filter_by(id=sid).first()

    if only_owned:
        return Server.query.filter_by(
            id=sid, user_id=current_user.id).first()

    return Server.query.filter(
        Server.id == sid,
        or_(
            Server.user_id == current_user.id,
            _shared_server_condition()
        )
    ).first()


# servergroup.id is an INTEGER column.
_MAX_GROUP_ID = 2 ** 31 - 1


def get_server_group(gid,hide_shared=False):
    """Fetch a server group by ID, verifying user access.

    See get_server_groups_for_user() docstring for the underlying access logic.
    Returns the group if the user owns it, or if it contains shared servers.
    Returns None otherwise, including when gid is None (which would
    otherwise match every visible group) or is neither an int nor a
    string of digits within the range of the id column.

    gid often comes from request data, where the server dialog sends it
    as a string. It is converted to an int here, as a string would be
    bound as VARCHAR, and a PostgreSQL configuration database has no
    integer = varchar operator (SQLite converts it silently). Anything
    else, such as a float, is refused rather than truncated, as callers
    store the gid they were given, which must be the group checked here.
    """
    if isinstance(gid, str):
        if not (gid.isascii() and gid.isdigit()):
            return None
        # Leading zeros are dropped and the length checked first, to keep
        # int() within Python's digit limit.
        digits = gid.lstrip('0') or '0'
        if len(digits) > len(str(_MAX_GROUP_ID)):
            return None
        gid = int(digits)
    elif type(gid) is not int:
        # Also refuses None, which would otherwise match every visible
        # group, and bool, which is a subclass of int.
        return None

    # An id outside the integer column's range cannot be bound.
    if not 0 < gid <= _MAX_GROUP_ID:
        return None

    sg = get_server_groups_for_user(servergroup_id=gid,
                                    hide_shared=hide_shared)

    if sg:
        return sg[0]

    return None


def get_server_groups_for_user(hide_shared=False, servergroup_id=None):
    """Return a list for server groups visible to the current user.

    Args:
        hide_shared: If True, only return groups owned by the current user.
        servergroup_id: If provided, filter to a specific server group ID.

    See get_server_groups_for_user_query() docstring for the underlying query
    logic.
    """

    sg = get_server_groups_for_user_query(hide_shared=hide_shared,
                                          servergroup_id=servergroup_id)

    result_list = []

    for row in sg.all():
        group = row.ServerGroup
        group.is_shared_group = row.is_shared_group
        group.is_first_user_group = row.is_first_user_group
        result_list.append(group)

    return result_list


def get_server_groups_for_user_query(hide_shared=False, servergroup_id=None):
    """Return a query for server groups visible to the current user.

    Includes groups owned by the user plus groups containing shared
    servers (Server.shared=True, visible to all authenticated users).
    For OAuth2 users with a server group claim, groups of shared servers
    are only included if their name was granted by the claim.

    is_shared_group is an additional column indicating if the group is a group
    not owned by the user and contains shared servers.

    The Administrator role does not grant visibility into other
    users' private groups — admins see the same set as a regular
    user with the same ownership and sharing configuration.
    """

    ServerGroupAlias = db.aliased(ServerGroup)

    min_id_subquery = (
        db.session.query(func.min(ServerGroupAlias.id))
        .filter(
            ServerGroupAlias.user_id == current_user.id
        )
        .correlate(ServerGroup)
        .scalar_subquery()
    )

    is_first_user_group = (
        (ServerGroup.id == min_id_subquery)
        .label('is_first_user_group')
    )

    if not config.SERVER_MODE:
        query = ServerGroup.query.add_columns(
            literal(0).label('is_shared_group'),
            is_first_user_group
        ).filter(ServerGroup.user_id == current_user.id)

        if servergroup_id is not None:
            query = query.filter(ServerGroup.id == servergroup_id)

        return query.order_by(ServerGroup.id)

    query = ServerGroup.query.add_columns(
        (ServerGroup.user_id != current_user.id)
        .label('is_shared_group'),
        is_first_user_group
    )

    if hide_shared:
        # Owned groups only. Write paths (e.g. renaming a group) rely on
        # this, so it must not be widened.
        query = query.filter(ServerGroup.user_id == current_user.id)
    else:
        has_shared_servers = (
            db.session.query(Server.id)
            .filter(
                Server.servergroup_id == ServerGroup.id,
                Server.shared
            )
            .exists()
        )

        claim_groups = _oauth2_server_group_claims()
        if claim_groups is not None:
            has_shared_servers = and_(
                has_shared_servers,
                ServerGroup.name.in_(claim_groups)
            )

        query = query.filter(
            or_(
                ServerGroup.user_id == current_user.id,
                has_shared_servers
            )
        )

    if servergroup_id is not None:
        query = query.filter(ServerGroup.id == servergroup_id)

    query = query.order_by(
        case((ServerGroup.user_id == current_user.id, 0),else_=1),
        ServerGroup.id
    )

    return query


def get_user_server_query():
    """Return a base query for servers accessible to the current user.

    Includes owned servers + shared servers (visible to all users, subject
    to any OAuth2 server group claim).

    The Administrator role does not grant visibility into other
    users' private servers.
    """
    if not config.SERVER_MODE:
        return Server.query

    return Server.query.filter(
        or_(
            Server.user_id == current_user.id,
            _shared_server_condition()
        )
    )
