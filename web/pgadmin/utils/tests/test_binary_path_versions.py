##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Check that the binary path settings cover every supported major version.

Each major version needs a row in BINARY_PATHS (which builds the grids
under Preferences > Paths > Binary paths) and a matching "pg-N" or
"ppas-N" key in config.DEFAULT_BINARY_PATHS and config.FIXED_BINARY_PATHS.
Adding a version in one place and not the others leaves it impossible to
configure, so these tests compare the lists against each other.
"""

import config
from pgadmin.utils.constants import BINARY_PATHS
from pgadmin.utils.route import BaseTestGenerator

# The newest major version pgAdmin offers a binary path for.
LATEST_SUPPORTED_MAJOR = 19


class BinaryPathVersionsTestCase(BaseTestGenerator):
    """BINARY_PATHS and the config dictionaries must agree."""

    scenarios = [
        ('PostgreSQL', dict(paths_key='pg_bin_paths', config_prefix='pg',
                            label='PostgreSQL')),
        ('EDB Advanced Server', dict(paths_key='as_bin_paths',
                                     config_prefix='ppas',
                                     label='EDB Advanced Server')),
    ]

    def runTest(self):
        entries = BINARY_PATHS[self.paths_key]
        majors = [int(e['version']) // 10000 for e in entries]

        self.assertEqual(majors[-1], LATEST_SUPPORTED_MAJOR)
        self.assertEqual(majors,
                         list(range(majors[0], LATEST_SUPPORTED_MAJOR + 1)))

        for major, entry in zip(majors, entries):
            self.assertEqual(entry['version'], str(major * 10000))
            self.assertEqual(entry['next_major_version'],
                             str((major + 1) * 10000))
            self.assertEqual(entry['serverType'],
                             '{0} {1}'.format(self.label, major))

        expected_keys = {self.config_prefix} | {
            '{0}-{1}'.format(self.config_prefix, major) for major in majors
        }
        for name in ('DEFAULT_BINARY_PATHS', 'FIXED_BINARY_PATHS'):
            keys = {k for k in getattr(config, name)
                    if k == self.config_prefix or
                    k.startswith(self.config_prefix + '-')}
            self.assertEqual(keys, expected_keys, name)
