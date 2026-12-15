##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import os
from flask import g


def db_upgrade(app):
    # Flask-Migrate pulls in Alembic, about 110ms of imports, and is only
    # needed when a schema migration actually runs, so it is imported and
    # registered here rather than on every application start.
    import flask_migrate
    from pgadmin.model import db
    from pgadmin.utils import u_encode, fs_encoding

    if 'migrate' not in app.extensions:
        flask_migrate.Migrate(app, db)

    with app.app_context():
        migration_folder = os.path.join(
            os.path.dirname(os.path.realpath(u_encode(__file__, fs_encoding))),
            os.pardir, os.pardir,
            'migrations'
        )
        # Below line is a workaround to make Flask-Migrate>=4.0.6 work.
        g.x_arg = []
        flask_migrate.upgrade(migration_folder)
