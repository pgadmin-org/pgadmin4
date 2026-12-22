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

from pgadmin.utils.driver import get_driver
from pgadmin.utils.route import BaseTestGenerator
from config import PG_DEFAULT_DRIVER

TEMPLATES = os.path.join(os.path.dirname(os.path.realpath(__file__)),
                         '..', 'templates')
SCHEMA_TEMPLATES = os.path.join(TEMPLATES, '..', '..', 'templates')


def render_update(template_path, spcname):
    """Render an update template the way the dialog's data would drive it."""
    app = Flask(__name__)
    app.jinja_loader = FileSystemLoader([TEMPLATES, SCHEMA_TEMPLATES])
    driver = get_driver(PG_DEFAULT_DRIVER)
    app.jinja_env.filters['qtIdent'] = driver.qtIdent
    app.jinja_env.filters['qtLiteral'] = driver.qtLiteral

    with app.app_context():
        return render_template(
            template_path,
            conn=None,
            # The shape the server builds for an update that only changes
            # the tablespace.
            data={'name': 'mv1', 'schema': 'public', 'spcname': spcname,
                  'recreate': False,
                  'vacuum_data': {'changed': [], 'reset': []}},
            o_data={'name': 'mv1', 'schema': 'public',
                    'spcname': 'pg_default'})


def render_create(template_path, spcname):
    """Render a create template for a materialised view in a tablespace."""
    app = Flask(__name__)
    app.jinja_loader = FileSystemLoader([TEMPLATES, SCHEMA_TEMPLATES])
    driver = get_driver(PG_DEFAULT_DRIVER)
    app.jinja_env.filters['qtIdent'] = driver.qtIdent
    app.jinja_env.filters['qtLiteral'] = driver.qtLiteral

    with app.app_context():
        return render_template(
            template_path,
            conn=None,
            data={'name': 'mv1', 'schema': 'public', 'spcname': spcname,
                  'definition': 'SELECT 1 AS c', 'vacuum_data': [],
                  'with_data': True})


class MViewUpdateTablespaceTemplates(BaseTestGenerator):
    """
    Changing only the tablespace of a materialised view must generate
    SET TABLESPACE, with the name quoted, on PostgreSQL and on EPAS. The
    dialog sends the tablespace as spcname.
    """

    scenarios = [
        ('Change the tablespace on {0} {1}'.format(server, version),
         dict(template_path='mviews/{0}/{1}/sql/update.sql'.format(
             server, version), spcname=spcname, expected=expected))
        for server in ('pg', 'ppas')
        for version in ('default', '15_plus')
        for spcname, expected in (
            ('ts_one', 'SET TABLESPACE ts_one;'),
            ('My Space', 'SET TABLESPACE "My Space";'),
            ('TS', 'SET TABLESPACE "TS";'),
            ('ts"x', 'SET TABLESPACE "ts""x";'),
        )
    ]

    def runTest(self):
        sql = render_update(self.template_path, self.spcname)

        self.assertIn(
            'ALTER MATERIALIZED VIEW IF EXISTS public.mv1', sql)
        self.assertIn(self.expected, sql)


class MViewUpdateSameTablespaceTemplates(BaseTestGenerator):
    """Leaving the tablespace alone must not generate any SQL."""

    scenarios = [
        ('Keep the tablespace on {0} {1}'.format(server, version),
         dict(template_path='mviews/{0}/{1}/sql/update.sql'.format(
             server, version)))
        for server in ('pg', 'ppas')
        for version in ('default', '15_plus')
    ]

    def runTest(self):
        sql = render_update(self.template_path, 'pg_default')

        self.assertNotIn('SET TABLESPACE', sql)


class MViewCreateTablespaceTemplates(BaseTestGenerator):
    """The tablespace of a new materialised view must be quoted."""

    scenarios = [
        ('Create in a tablespace on {0} {1}'.format(server, version),
         dict(template_path='mviews/{0}/{1}/sql/create.sql'.format(
             server, version), spcname=spcname, expected=expected))
        for server in ('pg', 'ppas')
        for version in ('default', '15_plus')
        for spcname, expected in (
            ('ts_one', 'TABLESPACE ts_one\nAS'),
            ('My Space', 'TABLESPACE "My Space"\nAS'),
            ('TS', 'TABLESPACE "TS"\nAS'),
            ('ts"x', 'TABLESPACE "ts""x"\nAS'),
        )
    ]

    def runTest(self):
        sql = render_create(self.template_path, self.spcname)

        self.assertIn(self.expected, sql)
