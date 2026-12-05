##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Remove the owner's OAuth client secret and password connection
parameters from shared server user records

A user's sharedserver record was created with a copy of the owner's
oauth_client_secret and password connection parameters. They are now
treated like the owner's other credentials and never copied, so the
copies already made are removed. Only a copy that equals the owner's
current value is removed: a user who has since set a different value of
their own keeps it, and so does a user whose copy no longer matches
because the owner has changed or removed theirs since.

A user whose copy was removed, because they were relying on it,
and must enter their own: the OAuth client secret in the server dialog,
and a password connection parameter likewise (pgAdmin still prompts for
the connection password itself when it connects).

Revision ID: sharedserver_drop_owner_secrets
Revises: sharedserver_drop_sslpassword
Create Date: 2026-11-25

"""
import json

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'sharedserver_drop_owner_secrets'
down_revision = 'sharedserver_drop_sslpassword'
branch_labels = None
depends_on = None

OWNER_SECRETS = ('oauth_client_secret', 'password')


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
        if params is None or owner_params is None:
            continue
        copied = [key for key in OWNER_SECRETS
                  if key in params and key in owner_params and
                  params[key] == owner_params[key]]
        if not copied:
            continue
        params = {k: v for k, v in params.items() if k not in copied}
        conn.execute(shared.update().where(shared.c.id == row.id)
                     .values(connection_params=params))


def downgrade():
    # pgAdmin only upgrades, downgrade not implemented.
    pass
