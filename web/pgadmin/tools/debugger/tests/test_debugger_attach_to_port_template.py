##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import os

from flask import Flask, render_template
from jinja2 import FileSystemLoader

from pgadmin.utils.route import BaseTestGenerator


class DebuggerAttachToPortTemplate(BaseTestGenerator):
    """
    On PostgreSQL 17 and later the debugger plugin reports the target's
    ProcNumber, which starts at 0, as the port to attach to, so port 0 must
    still produce the attach query.
    """

    scenarios = [
        ('Debugger attach to port {0}: port {1}'.format(version, port),
         dict(template_path='debugger/sql/{0}/attach_to_port.sql'.format(
             version), port=port))
        for version in ('v1', 'v3') for port in (0, 7)
    ]

    def runTest(self):
        app = Flask(__name__)
        app.jinja_loader = FileSystemLoader(
            os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         '..', 'templates'))

        with app.app_context():
            sql = render_template(self.template_path, port=self.port)

        self.assertEqual(
            sql.strip(),
            'SELECT * FROM pldbg_attach_to_port({0}::int)'.format(self.port))
