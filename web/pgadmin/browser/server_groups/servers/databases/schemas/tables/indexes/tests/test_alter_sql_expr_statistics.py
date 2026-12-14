##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Regression test for #11080: Index SQL generation must preserve explicit
SET STATISTICS targets on expression columns in indexes/sql/default/alter.sql.
"""

import os

import pgadmin
from flask import Flask, render_template
from jinja2 import FileSystemLoader

from pgadmin.utils.driver import get_driver
from pgadmin.utils.route import BaseTestGenerator
from config import PG_DEFAULT_DRIVER


class _FakeConn:
    conn = None

    def __bool__(self):
        return True


class _FakeApp(Flask):
    def __init__(self, template_root):
        super().__init__('')
        driver = get_driver(PG_DEFAULT_DRIVER, self)
        self.jinja_env.filters['qtIdent'] = driver.qtIdent
        self.jinja_env.filters['qtLiteral'] = driver.qtLiteral
        self.jinja_env.loader = FileSystemLoader([template_root])


_TEMPLATE_ROOT = os.path.join(
    os.path.dirname(pgadmin.__file__), 'browser', 'server_groups', 'servers',
    'databases', 'schemas', 'tables', 'templates')


class IndexAlterSQLExprStatisticsTestCase(BaseTestGenerator):
    """Reverse-engineered index SQL emits ALTER INDEX ... ALTER COLUMN ...
    SET STATISTICS for expression columns with explicit statistics targets."""

    scenarios = [
        ('emits SET STATISTICS for positive target on expression column', dict(
            name='idx_lower',
            columns=[dict(col_num=1, is_exp=True, statistics=37)],
            expected='ALTER INDEX stats_test.idx_lower\n'
                     '    ALTER COLUMN 1 SET STATISTICS 37;',
        )),
        ('emits SET STATISTICS 0 on expression column', dict(
            name='idx_mixed',
            columns=[
                dict(col_num=1, is_exp=False, statistics=-1),
                dict(col_num=2, is_exp=True, statistics=0),
            ],
            expected='ALTER INDEX stats_test.idx_mixed\n'
                     '    ALTER COLUMN 2 SET STATISTICS 0;',
        )),
        ('omits SET STATISTICS when target is default -1 (PG <= 16)', dict(
            name='idx_lower',
            columns=[dict(col_num=1, is_exp=True, statistics=-1)],
            expected='',
        )),
        ('omits SET STATISTICS when target is None (PG 17+)', dict(
            name='idx_lower',
            columns=[dict(col_num=1, is_exp=True, statistics=None)],
            expected='',
        )),
        ('omits SET STATISTICS for non-expression column', dict(
            name='idx_plain',
            columns=[dict(col_num=1, is_exp=False, statistics=37)],
            expected='',
        )),
        ('omits SET STATISTICS when index name is not provided', dict(
            name='',
            columns=[dict(col_num=1, is_exp=True, statistics=37)],
            expected='',
        )),
    ]

    def setUp(self):
        self.app_under_test = _FakeApp(_TEMPLATE_ROOT)

    def runTest(self):
        conn = _FakeConn()
        data = dict(
            name=self.name,
            schema='stats_test',
            table='t',
            indisclustered=False,
            description=None,
            columns=self.columns,
        )

        with self.app_under_test.app_context():
            rendered = render_template(
                'indexes/sql/default/alter.sql', data=data, conn=conn
            ).strip()

        self.assertEqual(self.expected, rendered)

    def tearDown(self):
        pass
