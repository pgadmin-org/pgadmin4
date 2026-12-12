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
from jinja2 import FileSystemLoader, ChoiceLoader

from pgadmin import VersionedTemplateLoader
from pgadmin.utils.route import BaseTestGenerator
from pgadmin import tools


class TestExplainPlanTemplates(BaseTestGenerator):
    scenarios = [
        (
            'When rendering the default template, '
            'when summary is present,'
            'it returns the explain plan with summary',
            dict(
                template_path='sqleditor/sql/default/explain_plan.sql',
                input_parameters=dict(
                    sql='SELECT * FROM places',
                    format='yaml',
                    buffers=True,
                    timing=False,
                    summary=True
                ),
                sql_statement='SELECT * FROM places',
                expected_return_value='EXPLAIN '
                                      '(FORMAT YAML, TIMING false, '
                                      'BUFFERS true, SUMMARY true) '
                                      'SELECT * FROM places'
            )
        ),
        (
            'When rendering the default template, '
            'when settings is present,'
            'it returns the explain plan with settings',
            dict(
                template_path='sqleditor/sql/default/explain_plan.sql',
                input_parameters=dict(
                    sql='SELECT * FROM places',
                    format='json',
                    buffers=False,
                    timing=False,
                    summary=False,
                    settings=True
                ),
                sql_statement='SELECT * FROM places',
                expected_return_value='EXPLAIN '
                                      '(FORMAT JSON, TIMING false, '
                                      'BUFFERS false, SUMMARY false, '
                                      'SETTINGS true) '
                                      'SELECT * FROM places'
            )
        ),
        (
            'When rendering the default template, '
            'when wal is present,'
            'it returns the explain plan with wal',
            dict(
                template_path='sqleditor/sql/default/explain_plan.sql',
                input_parameters=dict(
                    sql='SELECT * FROM places',
                    format='json',
                    buffers=False,
                    timing=False,
                    summary=False,
                    wal=True
                ),
                sql_statement='SELECT * FROM places',
                expected_return_value='EXPLAIN '
                                      '(FORMAT JSON, TIMING false, '
                                      'BUFFERS false, SUMMARY false, '
                                      'WAL true) '
                                      'SELECT * FROM places'
            )
        ),
        (
            'PostgreSQL 19 enables I/O for Explain Analyze',
            dict(
                template_path='sqleditor/sql/#190000#/explain_plan.sql',
                input_parameters=dict(sql='SELECT 1', format='json',
                                      analyze=True, io=True),
                expected_return_value='EXPLAIN '
                                      '(FORMAT JSON, ANALYZE true, IO true) '
                                      'SELECT 1'
            )
        ),
        (
            'PostgreSQL 19 omits I/O for plain Explain',
            dict(
                template_path='sqleditor/sql/#190000#/explain_plan.sql',
                input_parameters=dict(sql='SELECT 1', format='json',
                                      analyze=False, io=True),
                expected_return_value='EXPLAIN '
                                      '(FORMAT JSON, ANALYZE false) SELECT 1'
            )
        ),
        (
            'PostgreSQL 18 ignores I/O',
            dict(
                template_path='sqleditor/sql/#180000#/explain_plan.sql',
                input_parameters=dict(sql='SELECT 1', format='json',
                                      analyze=True, io=True),
                expected_return_value='EXPLAIN '
                                      '(FORMAT JSON, ANALYZE true) SELECT 1'
            )
        ),
    ]

    def setUp(self):
        self.app = FakeApp()
        self.app.jinja_env.loader = VersionedTemplateLoader(self.app)

    def runTest(self):
        with self.app.app_context():
            result = render_template(self.template_path,
                                     **self.input_parameters)
            self.assertEqual(
                str(result).replace("\n", ""), self.expected_return_value)


class FakeApp(Flask):
    def __init__(self):
        super().__init__("")
        self.jinja_loader = ChoiceLoader([
            FileSystemLoader(
                os.path.dirname(os.path.realpath(__file__)) + "/../templates"
            ),
            FileSystemLoader(
                os.path.join(os.path.dirname(tools.__file__), 'templates')
            )
        ])
