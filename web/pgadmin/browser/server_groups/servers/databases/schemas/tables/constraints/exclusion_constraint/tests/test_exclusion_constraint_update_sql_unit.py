##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Render the update.sql of an exclusion constraint without a server."""

import os
import re

import pgadmin
from flask import Flask
from jinja2 import FileSystemLoader

from pgadmin.browser.server_groups.servers.databases.schemas.tables.\
    constraints.exclusion_constraint import utils as exclusion_utils
from pgadmin.utils.driver import get_driver
from pgadmin.utils.route import BaseTestGenerator
from config import PG_DEFAULT_DRIVER


class _FakeConn:
    conn = None

    def __init__(self, old_data):
        self.old_data = old_data
        self.scalar_queries = []

    def __bool__(self):
        return True

    def execute_dict(self, sql):
        return True, dict(rows=[self.old_data])

    def execute_scalar(self, sql):
        self.scalar_queries.append(sql)
        return True, 'pga_ts'


class _FakeApp(Flask):
    def __init__(self, template_roots):
        super().__init__('')
        driver = get_driver(PG_DEFAULT_DRIVER, self)
        self.jinja_env.filters['qtIdent'] = driver.qtIdent
        self.jinja_env.filters['qtLiteral'] = driver.qtLiteral
        self.jinja_env.trim_blocks = True
        self.jinja_env.loader = FileSystemLoader(template_roots)


_TEMPLATE_ROOTS = [
    os.path.join(os.path.dirname(pgadmin.__file__), 'browser',
                 'server_groups', 'servers', 'databases', 'schemas',
                 'tables', 'templates'),
]

_OLD = dict(name='t_excl', spcname='pga_ts2', fillfactor=None,
            comment=None)


class ExclusionConstraintUpdateSQLTestCase(BaseTestGenerator):
    """Tablespace changes made to an exclusion constraint."""

    scenarios = [
        ('Clearing the tablespace moves the index to the database default',
         dict(
             data=dict(spcname=None), o_data={},
             expected=['ALTER INDEX IF EXISTS public.t_excl '
                       'SET TABLESPACE pga_ts;'],
             not_expected=[], default_looked_up=True,
         )),
        ('Clearing the tablespace when there is none does nothing', dict(
            data=dict(spcname=None), o_data=dict(spcname=None),
            expected=[], not_expected=['SET TABLESPACE'],
            default_looked_up=False,
        )),
        ('Setting a tablespace uses that tablespace', dict(
            data=dict(spcname='pga_ts3'), o_data={},
            expected=['ALTER INDEX IF EXISTS public.t_excl '
                      'SET TABLESPACE pga_ts3;'],
            not_expected=[], default_looked_up=False,
        )),
        ('Other edits do not change the tablespace', dict(
            data=dict(comment='new'), o_data={},
            expected=["COMMENT ON CONSTRAINT t_excl ON public.t IS 'new';"],
            not_expected=['SET TABLESPACE'], default_looked_up=False,
        )),
    ]

    def runTest(self):
        o_data = dict(_OLD, **self.o_data)
        data = dict(self.data, schema='public', table='t')
        conn = _FakeConn(o_data)
        with _FakeApp(_TEMPLATE_ROOTS).app_context():
            sql, _ = exclusion_utils.get_sql(
                conn, data, 1, 2, 3,
                template_path='exclusion_constraint/sql/default')
        sql = re.sub(r'\s+', ' ', sql).strip()
        for expected in self.expected:
            self.assertIn(expected, sql)
        for not_expected in self.not_expected:
            self.assertNotIn(not_expected, sql)
        self.assertEqual(len(conn.scalar_queries),
                         1 if self.default_looked_up else 0)
