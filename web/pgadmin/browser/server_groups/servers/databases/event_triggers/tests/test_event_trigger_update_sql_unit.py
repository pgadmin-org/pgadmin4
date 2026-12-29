##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Render the event trigger update.sql template without a server."""

import os
import re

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
    def __init__(self, template_roots):
        super().__init__('')
        driver = get_driver(PG_DEFAULT_DRIVER, self)
        self.jinja_env.filters['qtIdent'] = driver.qtIdent
        self.jinja_env.filters['qtLiteral'] = driver.qtLiteral
        self.jinja_env.trim_blocks = True
        self.jinja_env.loader = FileSystemLoader(template_roots)


_SERVERS = os.path.join(
    os.path.dirname(pgadmin.__file__), 'browser', 'server_groups', 'servers')

_TEMPLATE_ROOTS = [
    os.path.join(_SERVERS, 'databases', 'event_triggers', 'templates'),
    os.path.join(_SERVERS, 'templates'),
    os.path.join(os.path.dirname(pgadmin.__file__), 'templates'),
]

_OLD = dict(
    name='et', eventowner='postgres', eventname='DDL_COMMAND_START',
    eventfunname='public.f1', enabled='O', when="'CREATE TABLE'",
    comment=None, seclabels=[])


class EventTriggerUpdateSQLTestCase(BaseTestGenerator):
    """Changes made to an event trigger in the properties dialog."""

    scenarios = [
        ('Clearing WHEN re-creates the trigger without a filter', dict(
            data=dict(when=''), o_data={},
            expected=['DROP EVENT TRIGGER IF EXISTS et;',
                      'CREATE EVENT TRIGGER et ON DDL_COMMAND_START '
                      'EXECUTE FUNCTION public.f1();'],
            not_expected=['WHEN TAG IN'],
        )),
        ('Re-creating keeps a disabled trigger disabled and its comment',
         dict(
             data=dict(eventfunname='public.f2'),
             o_data=dict(enabled='D', comment='audit'),
             expected=['ALTER EVENT TRIGGER et DISABLE;',
                       "COMMENT ON EVENT TRIGGER et IS 'audit';"],
             not_expected=[],
         )),
        ('Re-creating and enabling does not disable it again', dict(
            data=dict(eventfunname='public.f2', enabled='O'),
            o_data=dict(enabled='D'),
            expected=['ALTER EVENT TRIGGER et ENABLE;'],
            not_expected=['DISABLE'],
        )),
        ('Re-creating keeps the security labels', dict(
            data=dict(eventfunname='public.f2'),
            o_data=dict(seclabels=[dict(provider='p1', label='l1')]),
            expected=["SECURITY LABEL FOR p1 ON EVENT TRIGGER et IS 'l1';"],
            not_expected=[],
        )),
        ('Re-creating applies label changes after the old labels', dict(
            data=dict(eventfunname='public.f2', seclabels=dict(
                changed=[dict(provider='p1', label='new')],
                deleted=[dict(provider='p2', label='l2')])),
            o_data=dict(seclabels=[dict(provider='p1', label='old'),
                                   dict(provider='p2', label='l2')]),
            expected=[
                "SECURITY LABEL FOR p1 ON EVENT TRIGGER et IS 'old'; "
                "SECURITY LABEL FOR p2 ON EVENT TRIGGER et IS 'l2'; "
                "SECURITY LABEL FOR p2 ON EVENT TRIGGER et IS NULL; "
                "SECURITY LABEL FOR p1 ON EVENT TRIGGER et IS 'new';"],
            not_expected=[],
        )),
        ('Other edits do not repeat the security labels', dict(
            data=dict(comment='new'),
            o_data=dict(seclabels=[dict(provider='p1', label='l1')]),
            expected=["COMMENT ON EVENT TRIGGER et IS 'new';"],
            not_expected=['SECURITY LABEL'],
        )),
        ('Re-creating with a rename only uses the new name afterwards', dict(
            data=dict(name='et2', eventfunname='public.f2'), o_data={},
            expected=['CREATE EVENT TRIGGER et2 ON',
                      'ALTER EVENT TRIGGER et2 OWNER TO postgres;'],
            not_expected=['ALTER EVENT TRIGGER et OWNER'],
        )),
    ]

    def runTest(self):
        o_data = dict(_OLD, **self.o_data)
        data = dict(self.data)
        # The view always fills in the name from the old data.
        data.setdefault('name', o_data['name'])
        with _FakeApp(_TEMPLATE_ROOTS).app_context():
            sql = render_template('event_triggers/sql/default/update.sql',
                                  data=data, o_data=o_data, conn=_FakeConn())
        sql = re.sub(r'\s+', ' ', sql).strip()
        for expected in self.expected:
            self.assertIn(expected, sql)
        for not_expected in self.not_expected:
            self.assertNotIn(not_expected, sql)
