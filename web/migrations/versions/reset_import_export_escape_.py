##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Remove the old default Escape from the saved Import/Export settings.

Revision ID: reset_import_export_escape
Revises: widen_user_preferences_value
Create Date: 2026-12-22

"""
import json

import sqlalchemy as sa
from alembic import op


revision = 'reset_import_export_escape'
down_revision = 'widen_user_preferences_value'
branch_labels = None
depends_on = None


def upgrade():
    # The Import/Export dialog saved its old default Escape (') with the
    # other options and loads them over the new default. Remove it, so that
    # Escape follows Quote.
    meta = sa.MetaData()
    meta.reflect(op.get_bind(), only=('setting',), resolve_fks=False)
    setting_table = sa.Table('setting', meta)
    rows = op.get_bind().execute(
        setting_table.select().where(
            setting_table.c.setting == 'import_export_setting'
        )
    ).fetchall()

    for row in rows:
        try:
            settings = json.loads(row.value)
        except (TypeError, ValueError):
            continue

        if not isinstance(settings, dict) or \
                settings.get('quote') != '"' or \
                settings.get('escape') != "'":
            continue

        del settings['escape']
        op.execute(
            setting_table.update().where(
                setting_table.c.user_id == row.user_id,
                setting_table.c.setting == 'import_export_setting'
            ).values(value=json.dumps(settings))
        )


def downgrade():
    # pgAdmin only upgrades, downgrade not implemented.
    pass
