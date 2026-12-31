##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The pool of the configuration database uses the customised settings.

config.py imports pgadmin.model before it applies config_distro.py and the
other custom files, so settings read while that module is imported are
always the defaults (#11203). Each test creates the application in a fresh
interpreter with its own configuration file."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

from pgadmin.utils.route import BaseTestGenerator

_WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        *([os.pardir] * 3))

# Leaves the temporary file as the only custom configuration.
_LOAD_CONFIG = """
import json, sys
sys.modules['config_local'] = sys.modules['config_system'] = None
import config
"""

# Reports the size and the overflow of the pool as soon as the application has
# set up the database object, which does not connect yet.
_REPORT_POOL = _LOAD_CONFIG + """
from pgadmin import create_app
from pgadmin.model import db

init_app = db.init_app

def report_pool(app):
    init_app(app)
    with app.app_context():
        pool = db.engine.pool
        print(json.dumps([pool.size(), pool._max_overflow]))
    sys.exit()

db.init_app = report_pool
create_app()
"""

_START = _LOAD_CONFIG + """
from pgadmin import create_app
create_app()
"""


def _run(code, data_dir, settings):
    """Run code in a fresh interpreter with these custom settings."""
    config_path = os.path.join(data_dir, 'custom_config.py')
    with open(config_path, 'w') as config_file:
        config_file.write('\n'.join(
            ['DATA_DIR = {0!r}'.format(data_dir)] + settings))

    env = dict(os.environ, CONFIG_DISTRO_FILE_PATH=config_path)
    # The test runner sets the first one, which moves the database out of
    # data_dir. The second one can change the name of the file.
    for name in ('PGADMIN_TESTING_MODE', 'SQLITE_PATH'):
        env.pop(name, None)
    return subprocess.run([sys.executable, '-c', code], cwd=_WEB_DIR, env=env,
                          capture_output=True, text=True, timeout=120,
                          check=False)


class ConfigDBPoolSettingsTestCase(BaseTestGenerator):
    """Custom pool settings reach the engine of the configuration database."""

    scenarios = [
        ('The two pool settings are used', dict(
            settings=['CONFIG_DATABASE_CONNECTION_POOL_SIZE = 10',
                      'CONFIG_DATABASE_CONNECTION_MAX_OVERFLOW = 0'],
            expected=[10, 0])),
        ('SQLALCHEMY_ENGINE_OPTIONS overrides them one by one', dict(
            settings=['CONFIG_DATABASE_CONNECTION_POOL_SIZE = 10',
                      'CONFIG_DATABASE_CONNECTION_MAX_OVERFLOW = 0',
                      'SQLALCHEMY_ENGINE_OPTIONS = {"max_overflow": 3}'],
            expected=[10, 3])),
    ]

    def setUp(self):
        # No server needed: skip BaseTestGenerator's setup.
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        with tempfile.TemporaryDirectory() as data_dir:
            result = _run(_REPORT_POOL, data_dir, self.settings)

        self.assertEqual(result.returncode, 0, result.stderr)
        pool = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(pool, self.expected)


class ConfigDBSingleConnectionTestCase(BaseTestGenerator):
    """The application starts when the pool allows only one connection."""

    scenarios = [('With a new and with an existing database', dict())]

    def setUp(self):
        # No server needed: skip BaseTestGenerator's setup.
        unittest.TestCase.setUp(self)

    def tearDown(self):
        pass

    def runTest(self):
        settings = ['SERVER_MODE = False',
                    'CONFIG_DATABASE_CONNECTION_POOL_SIZE = 1',
                    'CONFIG_DATABASE_CONNECTION_MAX_OVERFLOW = 0',
                    'SQLALCHEMY_ENGINE_OPTIONS = {"pool_timeout": 2}']
        with tempfile.TemporaryDirectory() as data_dir:
            for start in ('new', 'existing'):
                result = _run(_START, data_dir, settings)
                self.assertEqual(result.returncode, 0,
                                 start + ' database: ' + result.stderr)
                self.assertTrue(
                    os.path.exists(os.path.join(data_dir, 'pgadmin4.db')))
