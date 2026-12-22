##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Every migration must be able to run on every configuration database.

alembic_version.version_num is VARCHAR(32). SQLite does not enforce that,
so a longer revision id passes every test on SQLite and then fails with
"value too long for type character varying(32)" on a PostgreSQL
configuration database, which stops pgAdmin starting. The migrations must
also form one chain: two heads make 'flask db upgrade' refuse to run."""

import glob
import os
import re
import unittest

from pgadmin.utils.route import BaseTestGenerator

_VERSIONS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    *([os.pardir] * 3), 'migrations', 'versions')

# The width of alembic_version.version_num.
MAX_REVISION_ID_LENGTH = 32


def _migrations():
    """(file name, revision, [down revisions]) of every migration."""
    found = []
    for path in sorted(glob.glob(os.path.join(_VERSIONS, '*.py'))):
        with open(path, encoding='utf-8') as f:
            source = f.read()
        revision = re.search(r"^revision = '([^']+)'", source, re.M)
        if revision is None:
            continue
        down = re.search(r'^down_revision = (.+)$', source, re.M)
        found.append((os.path.basename(path), revision.group(1),
                      re.findall(r"'([^']+)'", down.group(1))))
    return found


class MigrationRevisionIdsTestCase(BaseTestGenerator):
    """Revision ids fit alembic_version, and the migrations are one
    chain."""

    scenarios = [
        ('revision ids fit alembic_version.version_num',
         dict(check='check_lengths')),
        ('there is exactly one head',
         dict(check='check_one_head')),
        ('every down_revision names an existing migration',
         dict(check='check_down_revisions_exist')),
    ]

    def setUp(self):
        # No server needed: skip BaseTestGenerator's setup.
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        self.assertTrue(_migrations(), 'No migrations were found.')
        getattr(self, self.check)()

    def check_lengths(self):
        too_long = [(name, revision, len(revision))
                    for name, revision, _ in _migrations()
                    if len(revision) > MAX_REVISION_ID_LENGTH]
        self.assertEqual(
            too_long, [],
            'Revision ids must be at most {0} characters: {1}'.format(
                MAX_REVISION_ID_LENGTH, too_long))

    def check_one_head(self):
        migrations = _migrations()
        parents = {d for _, _, downs in migrations for d in downs}
        heads = [revision for _, revision, _ in migrations
                 if revision not in parents]
        self.assertEqual(len(heads), 1,
                         'Expected one head, found {0}'.format(heads))

    def check_down_revisions_exist(self):
        migrations = _migrations()
        revisions = {revision for _, revision, _ in migrations}
        missing = [(name, d) for name, _, downs in migrations
                   for d in downs if d not in revisions]
        self.assertEqual(missing, [],
                         'down_revision names no migration: {0}'.format(
                             missing))
