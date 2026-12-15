##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Dependencies that most starts never use are not imported at start.

Flask-Migrate (with Alembic) is only needed when a schema migration runs,
and paramiko only when an SSH tunnel is opened, so the modules that use
them import them on first use (#10221). This catches an import being
moved back to the top of one of those modules."""

import json
import os
import subprocess
import sys
import unittest

from pgadmin.utils.route import BaseTestGenerator

_WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        *([os.pardir] * 3))

_DEFERRED = ['flask_migrate', 'alembic', 'paramiko']

# Imports, in a fresh interpreter, the pgAdmin modules that use the deferred
# dependencies, then reports which of those dependencies got loaded.
_PROBE = """
import json, sys
import config
import pgadmin.setup
from pgadmin.utils.ssh_tunnel import SSHTunnel, SSHTunnelError
from pgadmin.utils.driver.psycopg3 import server_manager
print(json.dumps([m for m in {0!r} if m in sys.modules]))
""".format(_DEFERRED)


class StartupImportsTestCase(BaseTestGenerator):
    """Deferred dependencies stay out of sys.modules at import time."""

    scenarios = [
        ('flask_migrate, alembic and paramiko are not imported at start',
         dict()),
    ]

    def setUp(self):
        # No server needed: skip BaseTestGenerator's setup.
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        result = subprocess.run(
            [sys.executable, '-c', _PROBE], cwd=_WEB_DIR,
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        loaded = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(loaded, [],
                         'Imported at start: {0}'.format(loaded))
