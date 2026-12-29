##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Remove the length limit from stored user preferences.

Revision ID: widen_user_preferences_value
Revises: sharedserver_drop_owner_secrets
Create Date: 2026-12-18

"""
import sqlalchemy as sa
from alembic import op


revision = 'widen_user_preferences_value'
down_revision = 'sharedserver_drop_owner_secrets'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('user_preferences') as batch_op:
        batch_op.alter_column('value',
                              existing_type=sa.String(length=1024),
                              type_=sa.Text(),
                              existing_nullable=False)


def downgrade():
    # pgAdmin only upgrades, downgrade not implemented.
    pass
