##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Walk every DELETE route of the browser tree and check that the ones
which read the object ids from the request body reject a tampered ``ids``
value (CWE-89), a negative or padded id, and a body that is not a JSON
object.

The guard lives in ``NodeView.dispatch_request`` (and, for the plain Flask
table-constraints route, in the route itself), so it fires before any
database access. This test therefore needs no connected server: it sends a
real request through the logged-in test client to every rule that allows
DELETE and lives under the browser tree, with every URL converter filled
with the integer 1.

A route is asserted on only when the source of its view (every class in
its MRO except the shared node view base classes, or the view function
itself) mentions the ``ids`` request key. Every route walked is printed,
together with the reason for each one that is not asserted on, so the
skipped list can be reviewed to make sure no route that reads ``ids`` was
left out.
"""

import inspect
import json
import re

from pgadmin.browser.utils import NodeView, PGChildNodeView, PGChildModule
from pgadmin.utils.route import BaseTestGenerator

TAMPERED_IDS = '1; select pg_sleep(0)'

# The request key as a quoted literal, e.g. data['ids'] or .get("ids").
READS_IDS = re.compile(r'''['"]ids['"]''')

# These base classes carry the guard itself (and so mention 'ids'); they
# must not count as the view "reading" ids.
SHARED_BASES = (NodeView, PGChildNodeView, PGChildModule)


def _view_sources(view_func):
    """Return the source text(s) that make up the behaviour of a view."""
    view_class = getattr(view_func, 'view_class', None)
    sources = []
    if view_class is not None:
        for cls in view_class.__mro__:
            if cls is object or cls in SHARED_BASES:
                continue
            if cls.__module__.split('.')[0] != 'pgadmin':
                continue
            try:
                sources.append(inspect.getsource(cls))
            except (OSError, TypeError):
                pass
    else:
        try:
            sources.append(inspect.getsource(inspect.unwrap(view_func)))
        except (OSError, TypeError):
            pass
    return sources


def _reads_ids(view_func):
    return any(READS_IDS.search(src) for src in _view_sources(view_func))


def _fill_url(rule):
    """Build the URL of a rule with every converter set to 1."""
    values = {arg: 1 for arg in rule.arguments}
    return rule.build(values, append_unknown=False)[1]


class AllDeleteRoutesRejectBadIdsTestCase(BaseTestGenerator):
    """Every browser DELETE route that reads 'ids' must answer 400 to a
    tampered, negative or padded id, to a form-encoded body, and to a body
    that is not a JSON object."""

    scenarios = [('Walk every browser DELETE route', dict())]

    def setUp(self):
        pass

    def _browser_delete_rules(self):
        rules = []
        for rule in self.app.url_map.iter_rules():
            if 'DELETE' not in (rule.methods or ()):
                continue
            if not (rule.endpoint.startswith('browser.') or
                    rule.rule.startswith('/browser/')):
                continue
            rules.append(rule)
        return sorted(rules, key=lambda r: (r.rule, r.endpoint))

    def runTest(self):
        rules = self._browser_delete_rules()
        self.assertTrue(rules, 'No browser DELETE routes were found.')

        checked, skipped, failures = [], [], []

        for rule in rules:
            view_func = self.app.view_functions[rule.endpoint]
            url = _fill_url(rule)

            if not _reads_ids(view_func):
                reason = 'view source does not read "ids"'
                view_class = getattr(view_func, 'view_class', None)
                if view_class is not None and \
                        issubclass(view_class, NodeView):
                    # Informational only, never asserted on: a node view
                    # goes through the central guard, so probing it with
                    # a tampered body is safe.
                    probe = self.tester.delete(
                        url, data=json.dumps({'ids': [TAMPERED_IDS]}),
                        content_type='application/json')
                    reason += '; informational probe status {0}'.format(
                        probe.status_code)
                else:
                    reason += '; plain Flask route, not probed'
                skipped.append((rule.rule, rule.endpoint, reason))
                continue

            responses = [
                ('json', self.tester.delete(
                    url, data=json.dumps({'ids': [TAMPERED_IDS]}),
                    content_type='application/json')),
                ('form', self.tester.delete(
                    url, data={'ids': TAMPERED_IDS})),
            ]
            # Ids that are numbers of a kind the routes must never see.
            for label, bad in (('negative', -1), ('padded', ' 1 ')):
                responses.append((label, self.tester.delete(
                    url, data=json.dumps({'ids': [bad]}),
                    content_type='application/json')))
            # A body that is not a JSON object has no ids to read, and
            # must be refused rather than left for the route to choke on.
            for label, raw in (('broken-json', '{"ids": [1, 2'),
                               ('json-list', '[1, 2]'),
                               ('json-string', '"1"')):
                responses.append((label, self.tester.delete(
                    url, data=raw, content_type='application/json')))
            checked.append((rule.rule, rule.endpoint))

            for kind, resp in responses:
                if resp.status_code != 400:
                    failures.append(
                        '{0} {1} [{2}] ({3}) -> {4}: {5}'.format(
                            kind, url, rule.rule, rule.endpoint,
                            resp.status_code,
                            resp.get_data(as_text=True)[:300]))

        print('\n[delete-route walk] walked={0} asserted={1} skipped={2}'
              .format(len(rules), len(checked), len(skipped)))
        for rule_str, endpoint in checked:
            print('[delete-route walk] CHECKED {0} ({1})'.format(
                rule_str, endpoint))
        for rule_str, endpoint, reason in skipped:
            print('[delete-route walk] SKIPPED {0} ({1}): {2}'.format(
                rule_str, endpoint, reason))
        for failure in failures:
            print('[delete-route walk] FAILED {0}'.format(failure))

        self.assertEqual(
            failures, [],
            'These DELETE routes did not answer 400 to a bad ids '
            'body:\n{0}'.format('\n'.join(failures)))

    def tearDown(self):
        pass
