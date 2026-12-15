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


class ForeignTableSysObjectsTemplates(BaseTestGenerator):
    """
    The Inherits and column type lists of the foreign table dialog must
    honour the 'Show system objects?' preference, which the view passes to
    the templates as show_sys_objects.
    """

    scenarios = [
        ('Foreign table {0}: show_sys_objects={1}'.format(template, show),
         dict(template_path='foreign_tables/sql/default/' + template,
              show_sys_objects=show,
              catalog_filter="NOT IN ('information_schema')"))
        for template in ('get_tables.sql', 'types_condition.sql')
        for show in (True, False)
    ]

    def runTest(self):
        app = Flask(__name__)
        app.jinja_loader = FileSystemLoader(
            os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         '..', 'templates'))

        with app.app_context():
            sql = render_template(self.template_path, server_type='pg',
                                  show_sys_objects=self.show_sys_objects)

        if self.show_sys_objects:
            self.assertNotIn(self.catalog_filter, sql)
        else:
            self.assertIn(self.catalog_filter, sql)
