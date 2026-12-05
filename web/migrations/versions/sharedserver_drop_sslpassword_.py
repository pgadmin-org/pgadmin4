##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Remove the owner's SSL key password from shared server user records

A user's sharedserver record was created with a copy of the owner's
sslpassword connection parameter, which was then shown to that user.
It is now treated like the owner's other credentials and never copied,
so the copies already made are removed. Only a copy that equals the
owner's current value is removed: a user who has since set a different
SSL password of their own keeps it, and so does a user whose copy no
longer matches because the owner has changed or removed theirs since.

Revision ID: sharedserver_drop_sslpassword
Revises: server_auth_method
Create Date: 2026-11-16

"""
import json

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'sharedserver_drop_sslpassword'
down_revision = 'server_auth_method'
branch_labels = None
depends_on = None


def _as_dict(value):
    """The JSON value as a dict, or None if it is not an object.

    On a PostgreSQL configuration database pgAdmin gets JSON back as text,
    because it registers a text loader for the json type, so the value may
    arrive as a string. SQLite and a plain driver give a dict.
    """
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if not (inspector.has_table('server') and
            inspector.has_table('sharedserver')):
        return

    server = sa.table('server', sa.column('id', sa.Integer),
                      sa.column('connection_params', sa.JSON))
    shared = sa.table('sharedserver', sa.column('id', sa.Integer),
                      sa.column('osid', sa.Integer),
                      sa.column('connection_params', sa.JSON))

    rows = conn.execute(
        sa.select(shared.c.id, shared.c.connection_params,
                  server.c.connection_params.label('owner_params'))
        .select_from(shared.join(server, shared.c.osid == server.c.id))
    ).fetchall()

    for row in rows:
        params = _as_dict(row.connection_params)
        owner_params = _as_dict(row.owner_params)
        if params is None or owner_params is None or \
                'sslpassword' not in params or \
                params['sslpassword'] != owner_params.get('sslpassword'):
            continue
        params = dict(params)
        del params['sslpassword']
        conn.execute(shared.update().where(shared.c.id == row.id)
                     .values(connection_params=params))


def downgrade():
    # pgAdmin only upgrades, downgrade not implemented.
    pass
