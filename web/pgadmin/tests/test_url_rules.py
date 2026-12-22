##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""PgAdminRule saves memory by overriding private parts of Werkzeug's Rule,
so compare it with the original for every URL of pgAdmin."""

from werkzeug.exceptions import HTTPException
from werkzeug.routing import BuildError, IntegerConverter, Map, Rule

from pgadmin import PgAdminRule
from pgadmin.utils.route import BaseTestGenerator


def _outcome(func, *args):
    """Return the result, or what identifies the error raised instead."""
    try:
        return func(*args)
    except (HTTPException, BuildError, ValueError) as e:
        return type(e), getattr(e, 'new_url', None), \
            sorted(getattr(e, 'valid_methods', None) or ())


class UrlRulesTest(BaseTestGenerator):
    """Every URL is built and matched the way Werkzeug does it."""

    def setUp(self):
        # No server is needed.
        pass

    def runTest(self):
        app_map = self.app.url_map
        plain_map = Map(
            [Rule(rule.rule, **rule.get_empty_kwargs())
             for rule in app_map.iter_rules()],
            converters=app_map.converters)
        ours, plain = app_map.bind('localhost'), plain_map.bind('localhost')

        built = 0
        for rule in app_map.iter_rules():
            self.assertIsInstance(rule, PgAdminRule)
            # 'rule' and 'self' must work as names of query arguments.
            values = {'rule': 'x y', 'self': 1}
            for name in rule.arguments:
                is_int = isinstance(rule._converters.get(name),
                                    IntegerConverter)
                values[name] = 7 if is_int else 'a b'

            # Twice, as the function that builds it is compiled the first
            # time.
            for _ in range(2):
                url = _outcome(ours.build, rule.endpoint, values)
                self.assertEqual(
                    url, _outcome(plain.build, rule.endpoint, values))
            if not isinstance(url, str):
                continue

            built += 1
            path = url.partition('?')[0]
            for method in ('GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'):
                for tested in (path, path.rstrip('/')):
                    self.assertEqual(_outcome(ours.match, tested, method),
                                     _outcome(plain.match, tested, method))
        self.assertGreater(built, 1000)
