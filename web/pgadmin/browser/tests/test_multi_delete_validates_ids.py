##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Guard tests for the central CWE-89 defence on the node multi-delete
routes.

Every collection (multi-object) delete route reads the object ids from
the request body (``data['ids']``) and interpolates them into SQL. A
non-integer id was therefore an injection vector. Rather than patch each
of the ~70 routes, the ids are now validated at a single chokepoint --
``NodeView.dispatch_request`` -- via the shared ``coerce_object_ids``
helper, before any route runs. A delete whose body carries a non-integer
id, or whose body is not a JSON object, is rejected with ``bad_request``
there. A delete with no body (a single-object delete) is left alone.

These two tests together prove every route is covered, without a flaky
live walk of each one:

* ``CentralDeleteIdGuardTestCase`` drives ``dispatch_request`` directly
  and checks it blocks tampered ids and lets clean ones through.
* ``AllNodeViewsUseCentralDispatchTestCase`` walks every node view the
  app has loaded and fails if any overrides ``dispatch_request`` (which
  would bypass the guard). So the chokepoint cannot be silently skipped.

Per-value rejection rules are unit-tested in ``test_validate_object_ids``.
"""

import json

from pgadmin.browser.utils import NodeView, PGChildNodeView
from pgadmin.utils.ajax import make_json_response
from pgadmin.utils.route import BaseTestGenerator


def _request_args(case):
    """Build the test request arguments of a scenario: a JSON body (the
    default), a form body, a raw body that is sent as is, or no body."""
    if getattr(case, 'no_body', False):
        return dict()
    if getattr(case, 'as_form', False):
        return dict(data=case.body)
    if hasattr(case, 'raw_body'):
        return dict(data=case.raw_body,
                    content_type=getattr(case, 'content_type',
                                         'application/json'))
    return dict(data=json.dumps(case.body),
                content_type='application/json')


class _ProbeDeleteView(PGChildNodeView):
    """A minimal node view whose delete() records that it ran, so a test
    can tell whether the central id guard let the request through."""

    operations = {
        'delete': [
            {'delete': 'delete'},
            {'delete': 'delete'},
            {'delete': 'delete'},
        ]
    }

    def __init__(self):
        self.cmd = 'delete'
        self.delete_ran = False

    def check_args(self, **kwargs):
        return False, False

    def delete(self, *args, **kwargs):
        self.delete_ran = True
        return make_json_response(success=1)


class CentralDeleteIdGuardTestCase(BaseTestGenerator):
    """NodeView.dispatch_request must reject a delete whose body carries a
    non-integer id -- for every node view -- before the route runs, and
    must let a clean request through untouched."""

    scenarios = [
        ('Integer ids are let through', dict(
            body={'ids': [1, 2, 3]}, expect_ok=True)),
        ('Numeric-string ids are let through', dict(
            body={'ids': ['1', '2']}, expect_ok=True)),
        ('A body with no ids is left untouched', dict(
            body={'something': 'else'}, expect_ok=True)),
        ('Stacked-statement id is rejected', dict(
            body={'ids': ['1; DROP TABLE x; --']}, expect_ok=False)),
        ('Float id is rejected', dict(
            body={'ids': [1.9]}, expect_ok=False)),
        ('Bare string in place of a list is rejected', dict(
            body={'ids': '123'}, expect_ok=False)),
        ('Nested list id is rejected', dict(
            body={'ids': [[1, 2]]}, expect_ok=False)),
        ('None id is rejected', dict(
            body={'ids': [1, None]}, expect_ok=False)),
        # Many routes read the body as request.form when it is form
        # encoded; the guard must not be skipped for that body shape.
        ('Form-encoded ids are rejected', dict(
            body={'ids': '1; DROP TABLE x; --'}, as_form=True,
            expect_ok=False)),
        ('Form-encoded numeric ids are rejected too', dict(
            body={'ids': '123'}, as_form=True, expect_ok=False)),
        ('A negative id is rejected', dict(
            body={'ids': [-1]}, expect_ok=False)),
        ('An id padded with spaces is rejected', dict(
            body={'ids': [' 12 ']}, expect_ok=False)),
        # The body must be a JSON object. These used to be let through
        # and left to each route to fail on its own.
        ('A body that is not valid JSON is rejected', dict(
            raw_body='not json {', expect_ok=False)),
        ('A truncated JSON body is rejected', dict(
            raw_body='{"ids": [1, 2', expect_ok=False)),
        ('A JSON list body is rejected', dict(
            raw_body='[1, 2, 3]', expect_ok=False)),
        ('A JSON string body is rejected', dict(
            raw_body='"1; DROP TABLE x"', expect_ok=False)),
        ('A JSON null body is rejected', dict(
            raw_body='null', expect_ok=False)),
        ('A JSON number body is rejected', dict(
            raw_body='5', expect_ok=False)),
        ('A plain text body is rejected', dict(
            raw_body='ids=1', content_type='text/plain', expect_ok=False)),
        # A single-object delete sends no body at all and must still work.
        ('A delete with no body is let through', dict(
            no_body=True, expect_ok=True)),
        ('An empty JSON object is let through', dict(
            body={}, expect_ok=True)),
    ]

    def setUp(self):
        pass

    def runTest(self):
        probe = _ProbeDeleteView()
        request_args = _request_args(self)
        with self.app.test_request_context(method='DELETE', **request_args):
            response = probe.dispatch_request()

        if self.expect_ok:
            self.assertTrue(
                probe.delete_ran,
                'A valid delete request was blocked by the id guard.')
        else:
            self.assertFalse(
                probe.delete_ran,
                'delete() ran even though the request carried a '
                'non-integer id; the central guard did not block it.')
            self.assertEqual(
                response.status_code, 400,
                'A tampered-id delete must return 400 bad request.')

    def tearDown(self):
        pass


def _all_node_subclasses():
    """Every NodeView subclass the app has imported, at any depth."""
    seen = set()
    stack = [NodeView]
    while stack:
        cls = stack.pop()
        for sub in cls.__subclasses__():
            if sub not in seen:
                seen.add(sub)
                stack.append(sub)
    return seen


class AllNodeViewsUseCentralDispatchTestCase(BaseTestGenerator):
    """The CWE-89 id guard lives in NodeView.dispatch_request, so every
    node view must inherit it. A node view that defined its own
    dispatch_request would bypass the guard; this walk fails if any does,
    which is how a future multi-delete route cannot silently reopen the
    hole."""

    scenarios = [('every loaded node view inherits the central guard',
                  dict())]

    def setUp(self):
        pass

    def runTest(self):
        offenders = sorted(
            '{0}.{1}'.format(cls.__module__, cls.__name__)
            for cls in _all_node_subclasses()
            if 'dispatch_request' in cls.__dict__
        )
        self.assertEqual(
            offenders, [],
            'These node views override dispatch_request and so bypass the '
            'central multi-delete id guard (CWE-89): {0}'.format(offenders))

    def tearDown(self):
        pass


class ConstraintsMultiDeleteGuardTestCase(BaseTestGenerator):
    """The table-constraints multi-delete is a plain Flask route that calls
    each constraint view's delete() directly, so it never reaches
    NodeView.dispatch_request. It must validate its own ids (CWE-89)."""

    scenarios = [
        ('Injection payload in an id is rejected', dict(
            body={'ids': [{'_type': 'check_constraint',
                           'id': '1; DROP TABLE x; --'}]},
            expect_status=400)),
        ('A float id is rejected', dict(
            body={'ids': [{'_type': 'primary_key', 'id': 1.9}]},
            expect_status=400)),
        ('ids that is not a list is rejected', dict(
            body={'ids': '123'}, expect_status=400)),
        ('An entry that is not an object is rejected', dict(
            body={'ids': ['1']}, expect_status=400)),
        ('An entry with no id is rejected', dict(
            body={'ids': [{'_type': 'primary_key'}]}, expect_status=400)),
        ('An unhashable _type is rejected, not a 500', dict(
            body={'ids': [{'_type': ['x'], 'id': 1}]}, expect_status=400)),
        ('Form-encoded ids are rejected', dict(
            body={'ids': '1'}, as_form=True, expect_status=400)),
        ('A negative id is rejected', dict(
            body={'ids': [{'_type': 'primary_key', 'id': -1}]},
            expect_status=400)),
        ('An id padded with spaces is rejected', dict(
            body={'ids': [{'_type': 'primary_key', 'id': ' 1 '}]},
            expect_status=400)),
        # A body that is not a JSON object has no ids to read; it used to
        # raise and answer 500.
        ('A JSON list body is rejected, not a 500', dict(
            raw_body='[1, 2]', expect_status=400)),
        ('A JSON string body is rejected, not a 500', dict(
            raw_body='"1"', expect_status=400)),
        ('A JSON null body is rejected, not a 500', dict(
            raw_body='null', expect_status=400)),
        ('A body that is not valid JSON is rejected, not a 500', dict(
            raw_body='not json {', expect_status=400)),
        ('A delete with no body is rejected, not a 500', dict(
            no_body=True, expect_status=400)),
        ('Clean ids for an unknown type reach no view', dict(
            body={'ids': [{'_type': 'no_such_constraint', 'id': 1}]},
            expect_status=200)),
    ]

    def setUp(self):
        pass

    def runTest(self):
        import inspect
        from pgadmin.browser.server_groups.servers.databases.schemas.\
            tables import constraints

        request_args = _request_args(self)
        with self.app.test_request_context(method='DELETE', **request_args):
            # Unwrap the login decorator to call the route body directly.
            response = inspect.unwrap(constraints.delete)(
                gid=1, sid=1, did=1, scid=1, tid=1)
        self.assertEqual(response.status_code, self.expect_status)

    def tearDown(self):
        pass
