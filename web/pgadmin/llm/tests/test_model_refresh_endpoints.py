##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json
import os
import shutil
import tempfile
from unittest.mock import patch
from pgadmin.utils.route import BaseTestGenerator


class RefreshAnthropicEndpointTestCase(BaseTestGenerator):
    """Integration tests for Anthropic refresh endpoint error handling"""

    scenarios = [
        ('Bad api_key_file returns generic error', dict(
            post_data={'api_key_file': '/etc/passwd', 'api_url': ''},
            mock_validate_path_return=None,
            expect_error_contains='not permitted',
        )),
        ('Disallowed api_url returns rejection', dict(
            post_data={
                'api_key_file': '',
                'api_url': 'http://169.254.169.254/'
            },
            mock_validate_path_return='skip',
            mock_validate_url_return=False,
            expect_error_contains='not in the allowed list',
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        patches = [
            patch(
                'pgadmin.authenticate.mfa.utils.mfa_required',
                lambda f: f
            ),
        ]

        if self.mock_validate_path_return != 'skip':
            patches.append(patch(
                'pgadmin.llm.utils.validate_api_key_path',
                return_value=self.mock_validate_path_return
            ))

        if hasattr(self, 'mock_validate_url_return'):
            patches.append(patch(
                'pgadmin.llm.utils.validate_api_url',
                return_value=self.mock_validate_url_return
            ))

        for p in patches:
            p.start()

        try:
            response = self.tester.post(
                '/llm/models/anthropic/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertIn('error', data['data'])
            self.assertIn(
                self.expect_error_contains,
                data['data']['error']
            )
            # Ensure no file contents leak in the error
            self.assertNotIn(
                'root:', data['data'].get('error', '')
            )
        finally:
            for p in patches:
                p.stop()


class RefreshOpenAIEndpointTestCase(BaseTestGenerator):
    """Integration tests for OpenAI refresh endpoint error handling"""

    scenarios = [
        ('Bad api_key_file returns generic error', dict(
            post_data={'api_key_file': '/etc/passwd', 'api_url': ''},
            mock_validate_path_return=None,
            mock_validate_url_return='skip',
            expect_error_contains='not permitted',
        )),
        ('Disallowed api_url returns rejection', dict(
            post_data={
                'api_key_file': '',
                'api_url': 'http://169.254.169.254/'
            },
            mock_validate_path_return='skip',
            mock_validate_url_return=False,
            expect_error_contains='not in the allowed list',
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        patches = [
            patch(
                'pgadmin.authenticate.mfa.utils.mfa_required',
                lambda f: f
            ),
        ]

        if self.mock_validate_path_return != 'skip':
            patches.append(patch(
                'pgadmin.llm.utils.validate_api_key_path',
                return_value=self.mock_validate_path_return
            ))

        if hasattr(self, 'mock_validate_url_return') and \
                self.mock_validate_url_return != 'skip':
            patches.append(patch(
                'pgadmin.llm.utils.validate_api_url',
                return_value=self.mock_validate_url_return
            ))

        for p in patches:
            p.start()

        try:
            response = self.tester.post(
                '/llm/models/openai/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertIn('error', data['data'])
            self.assertIn(
                self.expect_error_contains,
                data['data']['error']
            )
            # Ensure no file contents leak in the error
            self.assertNotIn(
                'root:', data['data'].get('error', '')
            )
        finally:
            for p in patches:
                p.stop()


class RefreshOllamaEndpointTestCase(BaseTestGenerator):
    """Integration tests for Ollama refresh endpoint error handling"""

    scenarios = [
        ('Disallowed api_url returns rejection', dict(
            post_data={'api_url': 'http://169.254.169.254/'},
            mock_validate_url_return=False,
            expect_error_contains='not in the allowed list',
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required',
            lambda f: f
        ), patch(
            'pgadmin.llm.utils.validate_api_url',
            return_value=self.mock_validate_url_return
        ):
            response = self.tester.post(
                '/llm/models/ollama/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertIn('error', data['data'])
            self.assertIn(
                self.expect_error_contains,
                data['data']['error']
            )


class RefreshDockerEndpointTestCase(BaseTestGenerator):
    """Integration tests for Docker refresh endpoint error handling"""

    scenarios = [
        ('Disallowed api_url returns rejection', dict(
            post_data={'api_url': 'http://169.254.169.254/'},
            mock_validate_url_return=False,
            expect_error_contains='not in the allowed list',
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required',
            lambda f: f
        ), patch(
            'pgadmin.llm.utils.validate_api_url',
            return_value=self.mock_validate_url_return
        ):
            response = self.tester.post(
                '/llm/models/docker/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertIn('error', data['data'])
            self.assertIn(
                self.expect_error_contains,
                data['data']['error']
            )


# Happy-path integration tests. These bypass the network by mocking the
# _fetch_*_models helpers and assert that valid input flows through
# validation and back out as a models list.

_FAKE_MODELS = [
    {'label': 'fake-model-a', 'value': 'fake-model-a'},
    {'label': 'fake-model-b', 'value': 'fake-model-b'},
]


class RefreshAnthropicHappyPathTestCase(BaseTestGenerator):
    """Happy-path test: Anthropic refresh returns models when input valid."""

    scenarios = [
        ('Valid key file and URL returns models', dict(
            post_data={
                'api_key_file': '/tmp/fake-key',
                'api_url': 'https://api.anthropic.com/v1',
            },
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required', lambda f: f
        ), patch(
            'pgadmin.llm.utils.validate_api_url', return_value=True
        ), patch(
            'pgadmin.llm.utils.validate_api_key_path',
            return_value='/tmp/fake-key'
        ), patch(
            'pgadmin.llm.utils.read_api_key_file', return_value='sk-test'
        ), patch(
            'pgadmin.llm._fetch_anthropic_models', return_value=_FAKE_MODELS
        ):
            response = self.tester.post(
                '/llm/models/anthropic/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertNotIn('error', data['data'])
            self.assertEqual(data['data']['models'], _FAKE_MODELS)


class RefreshAdminKeyFileTestCase(BaseTestGenerator):
    """The preferences form shows the admin's key file when the user has not
    set one. The refresh must accept it, but only for the admin's URL."""

    scenarios = [
        ('Anthropic: URL of the admin', dict(
            provider='anthropic', api_url='', expect_key='sk-admin',
        )),
        ('OpenAI: URL of the admin', dict(
            provider='openai', api_url='', expect_key='sk-admin',
        )),
        ('OpenAI: URL of the user', dict(
            provider='openai', api_url='http://localhost:4000',
            expect_key=None,
        )),
    ]

    def setUp(self):
        fd, self.key_file = tempfile.mkstemp()
        with os.fdopen(fd, 'w') as f:
            f.write('sk-admin')

    def runTest(self):
        config_name = 'config.' + self.provider.upper()
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required', lambda f: f
        ), patch(
            'config.SERVER_MODE', True
        ), patch(
            config_name + '_API_KEY_FILE', self.key_file
        ), patch(
            config_name + '_API_URL', ''
        ), patch(
            'pgadmin.llm._fetch_{}_models'.format(self.provider),
            return_value=_FAKE_MODELS
        ) as fetch:
            response = self.tester.post(
                '/llm/models/{}/refresh'.format(self.provider),
                data=json.dumps({
                    'api_key_file': self.key_file,
                    'api_url': self.api_url,
                }),
                content_type='application/json',
                follow_redirects=True
            )

        self.assertEqual(
            json.loads(response.data)['data']['models'], _FAKE_MODELS)
        fetch.assert_called_once_with(self.expect_key, self.api_url)

    def tearDown(self):
        os.unlink(self.key_file)


class GetModelsAdminKeyFileTestCase(BaseTestGenerator):
    """The model list is loaded with the admin's key for the admin's URL. If
    the URL preference is rejected, nothing may be requested, instead of
    using the provider's default URL."""

    scenarios = [
        ('Anthropic: no URL set', dict(
            provider='anthropic', config_url='', pref_url=None,
            expect_args=('sk-admin', ''),
        )),
        ('OpenAI: no URL set', dict(
            provider='openai', config_url='', pref_url=None,
            expect_args=('sk-admin', ''),
        )),
        ('Anthropic: default URL entered explicitly', dict(
            provider='anthropic', config_url='',
            pref_url='https://api.anthropic.com/v1',
            expect_args=('sk-admin', 'https://api.anthropic.com/v1'),
        )),
        ('OpenAI: same URL as the admin', dict(
            provider='openai', config_url='http://localhost:4000/v1',
            pref_url='http://localhost:4000/v1',
            expect_args=('sk-admin', 'http://localhost:4000/v1'),
        )),
        ('Anthropic: rejected URL', dict(
            provider='anthropic', config_url='',
            pref_url='https://llm.example.com/v1', expect_args=None,
        )),
        ('OpenAI: rejected URL', dict(
            provider='openai', config_url='',
            pref_url='https://llm.example.com/v1', expect_args=None,
        )),
    ]

    def setUp(self):
        fd, self.key_file = tempfile.mkstemp()
        with os.fdopen(fd, 'w') as f:
            f.write('sk-admin')

    def runTest(self):
        prefs = {
            self.provider + '_api_url': self.pref_url,
            self.provider + '_api_key_file': self.key_file,
        }
        config_name = 'config.' + self.provider.upper()
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required', lambda f: f
        ), patch(
            'config.SERVER_MODE', True
        ), patch(
            'config.ALLOWED_LLM_API_URLS', [
                'https://api.anthropic.com:443',
                'https://api.openai.com:443',
                'http://localhost:*',
            ]
        ), patch(
            config_name + '_API_KEY_FILE', self.key_file
        ), patch(
            config_name + '_API_URL', self.config_url
        ), patch(
            'pgadmin.llm.utils._get_preference_value', side_effect=prefs.get
        ), patch(
            'pgadmin.llm._fetch_{}_models'.format(self.provider),
            return_value=_FAKE_MODELS
        ) as fetch:
            response = self.tester.get(
                '/llm/models/{}'.format(self.provider),
                follow_redirects=True
            )

        data = json.loads(response.data)['data']
        if self.expect_args is None:
            fetch.assert_not_called()
            self.assertEqual(data['models'], [])
            self.assertIn('not in the allowed list', data['error'])
        else:
            fetch.assert_called_once_with(*self.expect_args)
            self.assertEqual(data['models'], _FAKE_MODELS)

    def tearDown(self):
        os.unlink(self.key_file)


class UndecodableKeyFileTestCase(BaseTestGenerator):
    """A key file that cannot be decoded, e.g. one saved as UTF-16, must be
    reported as a missing key by the model list, the refresh and the chat,
    instead of failing with a server error."""

    scenarios = [
        ('Anthropic: admin file saved as UTF-16', dict(
            provider='anthropic', name='Anthropic', is_admin=True,
            file_content='sk-secret'.encode('utf-16'),
        )),
        ('OpenAI: admin file with invalid UTF-8', dict(
            provider='openai', name='OpenAI', is_admin=True,
            file_content=b'sk-secret\xff',
        )),
        ('Anthropic: user file with invalid UTF-8', dict(
            provider='anthropic', name='Anthropic', is_admin=False,
            file_content=b'sk-secret\xff',
        )),
        ('OpenAI: user file saved as UTF-16', dict(
            provider='openai', name='OpenAI', is_admin=False,
            file_content='sk-secret'.encode('utf-16'),
        )),
    ]

    def setUp(self):
        self.storage_dir = tempfile.mkdtemp()
        self.key_file = os.path.join(self.storage_dir, 'llm.key')
        with open(self.key_file, 'wb') as f:
            f.write(self.file_content)

    def runTest(self):
        from pgadmin.llm.client import get_llm_client, LLMClientError

        prefs = {self.provider + '_api_key_file': self.key_file}
        config_name = 'config.' + self.provider.upper()
        url = '/llm/models/' + self.provider
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required', lambda f: f
        ), patch(
            'config.SERVER_MODE', True
        ), patch(
            config_name + '_API_KEY_FILE',
            self.key_file if self.is_admin else ''
        ), patch(
            config_name + '_API_URL', ''
        ), patch(
            'pgadmin.llm.utils._get_user_storage_dirs',
            return_value=[] if self.is_admin else [self.storage_dir]
        ), patch(
            'pgadmin.llm.utils._get_preference_value', side_effect=prefs.get
        ), patch(
            'pgadmin.llm._fetch_{}_models'.format(self.provider)
        ) as fetch:
            with self.subTest('model list'):
                self.check_response(
                    self.tester.get(url, follow_redirects=True),
                    'No API key configured')
            with self.subTest('refresh'):
                self.check_response(
                    self.tester.post(
                        url + '/refresh',
                        data=json.dumps({
                            'api_key_file': self.key_file, 'api_url': ''
                        }),
                        content_type='application/json',
                        follow_redirects=True
                    ),
                    'No API key or custom URL provided')
            with self.subTest('chat'):
                with self.assertRaises(LLMClientError) as cm:
                    get_llm_client(self.provider)
                self.assertEqual(
                    cm.exception.error.message,
                    self.name + ' API key not configured')
            fetch.assert_not_called()

    def check_response(self, response, error):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            json.loads(response.data)['data'],
            {'models': [], 'error': error})

    def tearDown(self):
        shutil.rmtree(self.storage_dir, ignore_errors=True)


class RefreshOpenAIHappyPathTestCase(BaseTestGenerator):
    """Happy-path test: OpenAI refresh returns models when input valid."""

    scenarios = [
        ('Valid key file and URL returns models', dict(
            post_data={
                'api_key_file': '/tmp/fake-key',
                'api_url': 'https://api.openai.com/v1',
            },
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required', lambda f: f
        ), patch(
            'pgadmin.llm.utils.validate_api_url', return_value=True
        ), patch(
            'pgadmin.llm.utils.validate_api_key_path',
            return_value='/tmp/fake-key'
        ), patch(
            'pgadmin.llm.utils.read_api_key_file', return_value='sk-test'
        ), patch(
            'pgadmin.llm._fetch_openai_models', return_value=_FAKE_MODELS
        ):
            response = self.tester.post(
                '/llm/models/openai/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertNotIn('error', data['data'])
            self.assertEqual(data['data']['models'], _FAKE_MODELS)


class RefreshOllamaHappyPathTestCase(BaseTestGenerator):
    """Happy-path test: Ollama refresh returns models when input valid."""

    scenarios = [
        ('Valid URL returns models', dict(
            post_data={'api_url': 'http://localhost:11434'},
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required', lambda f: f
        ), patch(
            'pgadmin.llm.utils.validate_api_url', return_value=True
        ), patch(
            'pgadmin.llm._fetch_ollama_models', return_value=_FAKE_MODELS
        ):
            response = self.tester.post(
                '/llm/models/ollama/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertNotIn('error', data['data'])
            self.assertEqual(data['data']['models'], _FAKE_MODELS)


class RefreshDockerHappyPathTestCase(BaseTestGenerator):
    """Happy-path test: Docker refresh returns models when input valid."""

    scenarios = [
        ('Valid URL returns models', dict(
            post_data={'api_url': 'http://localhost:12434'},
        )),
    ]

    def setUp(self):
        pass

    def runTest(self):
        with patch(
            'pgadmin.authenticate.mfa.utils.mfa_required', lambda f: f
        ), patch(
            'pgadmin.llm.utils.validate_api_url', return_value=True
        ), patch(
            'pgadmin.llm._fetch_docker_models', return_value=_FAKE_MODELS
        ):
            response = self.tester.post(
                '/llm/models/docker/refresh',
                data=json.dumps(self.post_data),
                content_type='application/json',
                follow_redirects=True
            )

            self.assertEqual(response.status_code, 200)
            data = json.loads(response.data)
            self.assertNotIn('error', data['data'])
            self.assertEqual(data['data']['models'], _FAKE_MODELS)
