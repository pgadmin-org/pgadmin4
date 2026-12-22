##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################
import importlib.util
import os
import shutil
import ssl
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

import config
from pgadmin.utils.route import BaseTestGenerator

_WEB_DIR = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
_DOCKER_DIR = os.path.join(os.path.dirname(_WEB_DIR), 'pkg', 'docker')


class TestGunicornConfigTls(BaseTestGenerator):
    """The container's Gunicorn config applies TLS_MIN_VERSION to the HTTPS
    listener, loading tls.py by path rather than importing the Flask app."""

    scenarios = [
        ('Default is TLS 1.3', dict(setting='TLSv1.3',
                                    expected=ssl.TLSVersion.TLSv1_3)),
        ('TLSv1.2 is honoured', dict(setting='TLSv1.2',
                                     expected=ssl.TLSVersion.TLSv1_2)),
    ]

    def setUp(self):
        unittest.TestCase.setUp(self)
        if not os.path.isfile(os.path.join(_DOCKER_DIR,
                                           'gunicorn_config.py')):
            self.skipTest('pkg/docker is not available')
        # Mirror the container layout: gunicorn_config.py next to the
        # pgadmin package.
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'pgadmin', 'utils'))
        shutil.copy(os.path.join(_DOCKER_DIR, 'gunicorn_config.py'),
                    self.tmp)
        shutil.copy(os.path.join(_WEB_DIR, 'pgadmin', 'utils', 'tls.py'),
                    os.path.join(self.tmp, 'pgadmin', 'utils'))
        # The logging settings are read from this one, in another process.
        with open(os.path.join(self.tmp, 'config.py'), 'w') as f:
            f.write('JSON_LOGGER = True\n'
                    'CONSOLE_LOG_LEVEL = 25\n'
                    "CONSOLE_LOG_FORMAT_JSON = {'message': 'message'}\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def runTest(self):
        spec = importlib.util.spec_from_file_location(
            'test_gunicorn_config', os.path.join(self.tmp,
                                                 'gunicorn_config.py'))
        module = importlib.util.module_from_spec(spec)
        # gunicorn is not a pgAdmin requirement, so stub it for the import.
        with patch.dict(sys.modules, {'gunicorn': types.ModuleType(
                'gunicorn')}), \
                patch.object(config, 'TLS_MIN_VERSION', self.setting):
            spec.loader.exec_module(module)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            factory = MagicMock(return_value=context)
            result = module.ssl_context(MagicMock(), factory)

        factory.assert_called_once_with()
        self.assertIs(result, context)
        self.assertEqual(context.minimum_version, self.expected)
        self.assertIs(module.JSON_LOGGER, True)
        self.assertEqual(module.CONSOLE_LOG_LEVEL, 25)
        self.assertEqual(module.CONSOLE_LOG_FORMAT_JSON,
                         {'message': 'message'})

        with self.assertRaisesRegex(RuntimeError, 'configuration'):
            module._read_config('NO_SUCH_SETTING')
