##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import threading

import config as app_config
from pgAdmin4 import app
from pgadmin.utils.route import BaseTestGenerator
from regression.python_test_utils import test_utils as utils
from regression.python_test_utils.user_utils import add_user
from pgadmin.authenticate.registry import AuthSourceRegistry
from unittest.mock import patch, MagicMock, mock_open
from pgadmin.utils.constants import OAUTH2, INTERNAL
from flask import current_app, redirect


class Oauth2LoginMockTestCase(BaseTestGenerator):
    """
    This class checks oauth2  login functionality by mocking
    External Oauth2 Authentication.
    """

    scenarios = [
        ('Oauth2 External Authentication', dict(
            oauth2_provider='github',
            kind='external_redirect',
            profile={},
            id_token_claims=None,
        )),
        ('Oauth2 Authentication', dict(
            oauth2_provider='github',
            kind='login_success',
            profile={'email': 'oauth2@gmail.com'},
            id_token_claims=None,
        )),
        ('Oauth2 Additional Claims Authentication', dict(
            oauth2_provider='auth-with-additional-claim-check',
            kind='login_success',
            profile={'email': 'oauth2@gmail.com', 'wids': ['789']},
            id_token_claims=None,
        )),
        ('Oauth2 PKCE Support', dict(
            oauth2_provider='keycloak-pkce',
            kind='pkce',
            profile={},
            id_token_claims=None,
        )),
        ('Oauth2 Public Client PKCE Registration', dict(
            oauth2_provider='public-pkce',
            kind='public_pkce_registration',
            profile={},
            id_token_claims=None,
        )),
        ('Oauth2 Confidential Client Registration', dict(
            oauth2_provider='github',
            kind='confidential_registration',
            profile={},
            id_token_claims=None,
        )),
        ('Oauth2 Invalid Public Client Config', dict(
            oauth2_provider='invalid-public',
            kind='invalid_public_no_pkce',
            profile={},
            id_token_claims=None,
        )),
        ('Oauth2 Workload Identity Registration', dict(
            oauth2_provider='workload-identity',
            kind='workload_identity_registration',
            profile={},
            id_token_claims=None,
        )),
        ('Oauth2 Workload Identity Client Assertion', dict(
            oauth2_provider='workload-identity',
            kind='workload_identity_client_assertion',
            profile={},
            id_token_claims=None,
        )),
        ('Oauth2 Workload Identity Missing Token File', dict(
            oauth2_provider='workload-identity',
            kind='workload_identity_missing_token_file',
            profile={},
            id_token_claims=None,
        )),
        ('OIDC Uses ID Token Claims', dict(
            oauth2_provider='oidc-basic',
            kind='login_success',
            profile={},
            id_token_claims={'email': 'oidc@example.com', 'sub': 'abc'},
        )),
        ('OIDC Falls Back To Profile Email', dict(
            oauth2_provider='oidc-basic',
            kind='login_success',
            profile={'email': 'fallback@example.com'},
            id_token_claims={'sub': 'abc'},
        )),
        ('OIDC Username Claim Precedence', dict(
            oauth2_provider='oidc-username-claim',
            kind='login_success',
            profile={'email': 'email@example.com'},
            id_token_claims={'preferred_username': 'preferred-user'},
        )),
        ('OIDC Additional Claims Via ID Token', dict(
            oauth2_provider='oidc-additional-claims',
            kind='login_success',
            profile={'email': 'claims@example.com'},
            id_token_claims={'groups': ['group-a']},
        )),
        ('OIDC Additional Claims Rejected', dict(
            oauth2_provider='oidc-additional-claims',
            kind='login_failure',
            profile={'email': 'claims@example.com'},
            id_token_claims={'groups': ['group-b']},
        )),
        ('OIDC Server Group Claim Direct Mapping', dict(
            oauth2_provider='oidc-server-groups-direct',
            kind='login_success',
            profile={'email': 'claims@example.com'},
            id_token_claims={'pgadmin_server_groups': ['RO Server 1']},
            expected_server_groups=['RO Server 1'],
        )),
        ('OIDC Server Group Claim Value Mapping', dict(
            oauth2_provider='oidc-server-groups-mapped',
            kind='login_success',
            profile={'email': 'claims@example.com'},
            id_token_claims={'pgadmin_server_groups': ['readonly']},
            expected_server_groups=['RO Server 1', 'RO Server 2'],
        )),
        ('OIDC Server Group Claim Ignores Non-String Values', dict(
            oauth2_provider='oidc-server-groups-mapped',
            kind='login_success',
            profile={'email': 'claims@example.com'},
            id_token_claims={'pgadmin_server_groups': [
                {'id': 'readonly'}, 'Reporting', 42, 'readonly',
                'RO Server 1'
            ]},
            expected_server_groups=['Reporting', 'RO Server 1',
                                    'RO Server 2'],
        )),
        ('OIDC Server Group Claim Single String', dict(
            oauth2_provider='oidc-server-groups-direct',
            kind='login_success',
            profile={'email': 'claims@example.com'},
            id_token_claims={'pgadmin_server_groups': 'Reporting'},
            expected_server_groups=['Reporting'],
        )),
        ('OIDC Server Group Claim From Userinfo', dict(
            oauth2_provider='oidc-server-groups-direct',
            kind='login_success',
            profile={'email': 'claims@example.com',
                     'pgadmin_server_groups': ['Reporting']},
            id_token_claims={'sub': 'abc'},
            expected_server_groups=['Reporting'],
        )),
        ('OIDC Server Group Claim Missing', dict(
            oauth2_provider='oidc-server-groups-direct',
            kind='login_success',
            profile={'email': 'claims@example.com'},
            id_token_claims={'sub': 'abc'},
            expected_server_groups=[],
        )),
        ('OIDC Server Group Claim Not Stored On Rejected Login', dict(
            oauth2_provider='oidc-server-groups-additional-claims',
            kind='login_failure',
            profile={'email': 'claims@example.com'},
            id_token_claims={'groups': ['group-b'],
                             'pgadmin_server_groups': ['Reporting']},
        )),
        ('OIDC get_user_profile Fetches Userinfo For Server Groups', dict(
            oauth2_provider='oidc-server-groups-direct',
            kind='oidc_get_user_profile_server_groups',
            profile={},
            id_token_claims=None,
        )),
        ('OIDC Role Claim Gives Mapped Role', dict(
            oauth2_provider='oidc-role-claim',
            kind='login_success',
            profile={'email': 'role-admin@example.com'},
            id_token_claims={'groups': ['other', 'pgadmin-admins']},
            expected_role='Administrator',
        )),
        ('OIDC Role Claim Single String', dict(
            oauth2_provider='oidc-role-claim',
            kind='login_success',
            profile={'email': 'role-string@example.com'},
            id_token_claims={'groups': 'pgadmin-admins'},
            expected_role='Administrator',
        )),
        ('OIDC Role Claim Without Match Gives User Role', dict(
            oauth2_provider='oidc-role-claim',
            kind='login_success',
            profile={'email': 'role-user@example.com'},
            id_token_claims={'groups': ['other']},
            expected_role='User',
        )),
        ('OIDC Role Claim First Mapping Entry Wins', dict(
            oauth2_provider='oidc-role-claim',
            kind='login_success',
            profile={'email': 'role-order@example.com'},
            id_token_claims={'groups': ['pgadmin-users', 'pgadmin-admins']},
            expected_role='Administrator',
        )),
        ('OIDC Role Claim From Userinfo', dict(
            oauth2_provider='oidc-role-claim',
            kind='login_success',
            profile={'email': 'role-userinfo@example.com',
                     'groups': ['pgadmin-admins']},
            id_token_claims={'sub': 'abc'},
            expected_role='Administrator',
        )),
        ('OIDC Role Claim Unknown Role Keeps Role', dict(
            oauth2_provider='oidc-role-claim-unknown-role',
            kind='login_success',
            profile={'email': 'role-unknown@example.com'},
            id_token_claims={'groups': ['pgadmin-admins']},
            preexisting_admin=True,
            expected_role='Administrator',
        )),
        ('OIDC Role Claim Non-String Role Keeps Role', dict(
            oauth2_provider='oidc-role-claim-invalid-role',
            kind='login_success',
            profile={'email': 'role-invalid@example.com'},
            id_token_claims={'groups': ['pgadmin-admins']},
            preexisting_admin=True,
            expected_role='Administrator',
        )),
        ('OIDC Role Claim Does Not Let Unauthorised Users In', dict(
            oauth2_provider='oidc-role-claim-additional-claims',
            kind='role_claim_rejected_login',
            profile={'email': 'role-rejected@example.com'},
            id_token_claims={'groups': ['other']},
        )),
        ('OIDC Role Claim Removed At Next Login', dict(
            oauth2_provider='oidc-role-claim',
            kind='role_claim_removed',
            profile={'email': 'role-removed@example.com'},
            id_token_claims=None,
        )),
        ('OIDC get_user_profile Fetches Userinfo For Role Claim', dict(
            oauth2_provider='oidc-role-claim',
            kind='oidc_get_user_profile_role_claim',
            profile={},
            id_token_claims=None,
        )),
        ('OIDC get_user_profile Skips Userinfo', dict(
            oauth2_provider='oidc-basic',
            kind='oidc_get_user_profile_skip',
            profile={},
            id_token_claims=None,
        )),
        ('OIDC get_user_profile Calls Userinfo', dict(
            oauth2_provider='oidc-basic',
            kind='oidc_get_user_profile_call',
            profile={},
            id_token_claims=None,
        )),
        # PR 2 — auth_obj data-only refactor coverage.
        ('Session After Redirect Has Provider Name Not Live Object', dict(
            oauth2_provider='github',
            kind='session_state_after_redirect',
            profile={},
            id_token_claims=None,
        )),
        ('OAuth2 Callback Without Provider State Redirects', dict(
            oauth2_provider='github',
            kind='callback_missing_provider_state',
            profile={},
            id_token_claims=None,
        )),
        ('OAuth2 Failed Callback Clears Stored Logout URL', dict(
            oauth2_provider='github',
            kind='callback_login_failure_clears_logout_url',
            profile={},
            id_token_claims=None,
        )),
        ('Concurrent OAuth2 Callbacks Keep Their Own Provider', dict(
            oauth2_provider='github',
            other_provider='oidc-basic',
            kind='concurrent_callbacks',
            profile={},
            id_token_claims=None,
        )),
        ('OAuth2 Button Keeps The Login Page Language', dict(
            oauth2_provider='github',
            kind='oauth2_button_keeps_language',
            profile={},
            id_token_claims=None,
        )),
        ('OAuth2 Button While Logged In Keeps Auth Source', dict(
            oauth2_provider='github',
            kind='oauth2_button_while_logged_in',
            profile={},
            id_token_claims=None,
        )),
        ('OAuth2 openid Scope Without Metadata URL Fails Fast', dict(
            oauth2_provider='oidc-no-metadata',
            kind='openid_without_metadata_url',
            profile={},
            id_token_claims=None,
        )),
    ]

    @classmethod
    def setUpClass(cls):
        """Logout the test client as we are testing OAuth2 login scenarios."""
        cls.tester.logout()

    @staticmethod
    def _get_register_kwargs(mock_register, provider_name):
        for _args, _kwargs in mock_register.call_args_list:
            if _kwargs.get('name') == provider_name:
                return _kwargs
        raise AssertionError(
            f'OAuth.register was not called for provider: {provider_name}'
        )

    def setUp(self):
        app_config.AUTHENTICATION_SOURCES = [OAUTH2]
        self.app.PGADMIN_EXTERNAL_AUTH_SOURCE = OAUTH2
        # Ensure OAuth2 users can be created during tests.
        app_config.OAUTH2_AUTO_CREATE_USER = True
        app_config.OAUTH2_CONFIG = [
            {
                'OAUTH2_NAME': 'github',
                'OAUTH2_DISPLAY_NAME': 'Github',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL':
                    'https://github.com/login/oauth/access_token',
                'OAUTH2_AUTHORIZATION_URL':
                    'https://github.com/login/oauth/authorize',
                'OAUTH2_API_BASE_URL': 'https://api.github.com/',
                'OAUTH2_USERINFO_ENDPOINT': 'user',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_ICON': 'fa-github',
                'OAUTH2_BUTTON_COLOR': '#3253a8',
            },
            {
                'OAUTH2_NAME': 'auth-with-additional-claim-check',
                'OAUTH2_DISPLAY_NAME': 'Additional Authorization',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL':
                    'https://dummy.com/123/oauth2/v2.0/token',
                'OAUTH2_AUTHORIZATION_URL':
                    'https://dummy.com/123/oauth2/v2.0/authorize',
                'OAUTH2_API_BASE_URL': 'https://graph.dummy.com/v1.0/',
                'OAUTH2_USERINFO_ENDPOINT': 'me',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_ICON': 'briefcase',
                'OAUTH2_BUTTON_COLOR': '#0000ff',
                'OAUTH2_ADDITIONAL_CLAIMS': {
                    'groups': ['123', '456'],
                    'wids': ['789']
                }
            },
            {
                'OAUTH2_NAME': 'keycloak-pkce',
                'OAUTH2_DISPLAY_NAME': 'Keycloak with PKCE',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL':
                    'https://keycloak.org/auth/realms/TEST-REALM/protocol/'
                    'openid-connect/token',
                'OAUTH2_AUTHORIZATION_URL':
                    'https://keycloak.org/auth/realms/TEST-REALM/protocol/'
                    'openid-connect/auth',
                'OAUTH2_API_BASE_URL':
                    'https://keycloak.org/auth/realms/TEST-REALM',
                'OAUTH2_USERINFO_ENDPOINT': 'user',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SSL_CERT_VERIFICATION': True,
                'OAUTH2_ICON': 'fa-black-tie',
                'OAUTH2_BUTTON_COLOR': '#3253a8',
                'OAUTH2_CHALLENGE_METHOD': 'S256',
                'OAUTH2_RESPONSE_TYPE': 'code',
            },
            {
                'OAUTH2_NAME': 'public-pkce',
                'OAUTH2_DISPLAY_NAME': 'Public Client (PKCE)',
                'OAUTH2_CLIENT_ID': 'testclientid',
                # No secret: public client
                'OAUTH2_CLIENT_SECRET': '',
                'OAUTH2_TOKEN_URL': 'https://public.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://public.example/auth',
                'OAUTH2_API_BASE_URL': 'https://public.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SSL_CERT_VERIFICATION': True,
                'OAUTH2_CHALLENGE_METHOD': 'S256',
                'OAUTH2_RESPONSE_TYPE': 'code',
            },
            {
                'OAUTH2_NAME': 'oidc-basic',
                'OAUTH2_DISPLAY_NAME': 'OIDC Basic',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
            },
            {
                'OAUTH2_NAME': 'oidc-username-claim',
                'OAUTH2_DISPLAY_NAME': 'OIDC Username Claim',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_USERNAME_CLAIM': 'preferred_username',
            },
            {
                'OAUTH2_NAME': 'oidc-additional-claims',
                'OAUTH2_DISPLAY_NAME': 'OIDC Additional Claims',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_ADDITIONAL_CLAIMS': {
                    'groups': ['group-a']
                }
            },
            {
                'OAUTH2_NAME': 'oidc-server-groups-direct',
                'OAUTH2_DISPLAY_NAME': 'OIDC Server Groups Direct',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_SERVER_GROUP_CLAIM': 'pgadmin_server_groups',
            },
            {
                'OAUTH2_NAME': 'oidc-server-groups-mapped',
                'OAUTH2_DISPLAY_NAME': 'OIDC Server Groups Mapped',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_SERVER_GROUP_CLAIM': 'pgadmin_server_groups',
                'OAUTH2_SERVER_GROUP_CLAIM_MAPPING': {
                    'readonly': ['RO Server 1', 'RO Server 2']
                }
            },
            {
                'OAUTH2_NAME': 'oidc-server-groups-additional-claims',
                'OAUTH2_DISPLAY_NAME': 'OIDC Server Groups With Claims',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_ADDITIONAL_CLAIMS': {
                    'groups': ['group-a']
                },
                'OAUTH2_SERVER_GROUP_CLAIM': 'pgadmin_server_groups',
            },
            {
                'OAUTH2_NAME': 'oidc-role-claim',
                'OAUTH2_DISPLAY_NAME': 'OIDC Role Claim',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_ROLE_CLAIM': 'groups',
                'OAUTH2_ROLE_CLAIM_MAPPING': {
                    'pgadmin-admins': 'Administrator',
                    'pgadmin-users': 'User'
                },
            },
            {
                'OAUTH2_NAME': 'oidc-role-claim-unknown-role',
                'OAUTH2_DISPLAY_NAME': 'OIDC Role Claim Unknown Role',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_ROLE_CLAIM': 'groups',
                'OAUTH2_ROLE_CLAIM_MAPPING': {
                    'pgadmin-admins': 'No Such Role'
                },
            },
            {
                'OAUTH2_NAME': 'oidc-role-claim-invalid-role',
                'OAUTH2_DISPLAY_NAME': 'OIDC Role Claim Invalid Role',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_ROLE_CLAIM': 'groups',
                'OAUTH2_ROLE_CLAIM_MAPPING': {
                    'pgadmin-admins': ['Administrator']
                },
            },
            {
                'OAUTH2_NAME': 'oidc-role-claim-additional-claims',
                'OAUTH2_DISPLAY_NAME': 'OIDC Role Claim With Claims',
                'OAUTH2_CLIENT_ID': 'testclientid',
                'OAUTH2_CLIENT_SECRET': 'testclientsec',
                'OAUTH2_TOKEN_URL': 'https://oidc.example/token',
                'OAUTH2_AUTHORIZATION_URL': 'https://oidc.example/auth',
                'OAUTH2_API_BASE_URL': 'https://oidc.example/',
                'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://oidc.example/.well-known/openid-configuration',
                'OAUTH2_ADDITIONAL_CLAIMS': {
                    'groups': ['pgadmin-admins', 'pgadmin-users']
                },
                'OAUTH2_ROLE_CLAIM': 'groups',
                'OAUTH2_ROLE_CLAIM_MAPPING': {
                    'pgadmin-admins': 'Administrator'
                },
            }
        ]

    def runTest(self):
        """This function checks oauth2 login functionality."""
        if app_config.SERVER_MODE is False:
            self.skipTest(
                "Can not run Oauth2 Authentication in the Desktop mode."
            )

        self._reset_oauth2_state()

        if self.kind == 'external_redirect':
            self._test_external_authentication(self.oauth2_provider)
        elif self.kind == 'pkce':
            self._test_oauth2_authentication_with_pkce()
        elif self.kind == 'public_pkce_registration':
            self._test_public_client_pkce_registration()
        elif self.kind == 'confidential_registration':
            self._test_confidential_client_registration_unchanged()
        elif self.kind == 'invalid_public_no_pkce':
            self._test_public_client_missing_pkce_fails_fast()
        elif self.kind == 'workload_identity_registration':
            self._test_workload_identity_registration()
        elif self.kind == 'workload_identity_client_assertion':
            self._test_workload_identity_client_assertion()
        elif self.kind == 'workload_identity_missing_token_file':
            self._test_workload_identity_missing_token_file_fails_fast()
        elif self.kind == 'login_success':
            if getattr(self, 'preexisting_admin', False):
                add_user(self, self.profile['email'], OAUTH2,
                         role_name='Administrator')
            self._test_oauth2_login_success(
                self.oauth2_provider, self.profile, self.id_token_claims,
                getattr(self, 'expected_server_groups', None),
                getattr(self, 'expected_role', None)
            )
        elif self.kind == 'role_claim_rejected_login':
            self._test_oauth2_role_claim_rejected_login(
                self.oauth2_provider, self.profile, self.id_token_claims
            )
        elif self.kind == 'role_claim_removed':
            self._test_oauth2_role_claim_removed(
                self.oauth2_provider, self.profile
            )
        elif self.kind == 'oidc_get_user_profile_role_claim':
            self._test_oidc_get_user_profile_role_claim_userinfo(
                self.oauth2_provider
            )
        elif self.kind == 'login_failure':
            self._test_oauth2_login_failure(
                self.oauth2_provider, self.profile, self.id_token_claims
            )
        elif self.kind == 'oidc_get_user_profile_skip':
            self._test_oidc_get_user_profile_skip_userinfo(
                self.oauth2_provider
            )
        elif self.kind == 'oidc_get_user_profile_server_groups':
            self._test_oidc_get_user_profile_server_group_userinfo(
                self.oauth2_provider
            )
        elif self.kind == 'oidc_get_user_profile_call':
            self._test_oidc_get_user_profile_calls_userinfo(
                self.oauth2_provider
            )
        elif self.kind == 'session_state_after_redirect':
            self._test_session_state_after_redirect(self.oauth2_provider)
        elif self.kind == 'callback_missing_provider_state':
            self._test_oauth2_callback_missing_provider_state()
        elif self.kind == 'callback_login_failure_clears_logout_url':
            self._test_oauth2_callback_failure_clears_logout_url(
                self.oauth2_provider)
        elif self.kind == 'oauth2_button_keeps_language':
            self._test_oauth2_button_keeps_language(self.oauth2_provider)
        elif self.kind == 'oauth2_button_while_logged_in':
            self._test_oauth2_button_while_logged_in(self.oauth2_provider)
        elif self.kind == 'concurrent_callbacks':
            self._test_concurrent_callbacks_keep_own_provider(
                self.oauth2_provider, self.other_provider)
        elif self.kind == 'openid_without_metadata_url':
            self._test_openid_scope_without_metadata_url_fails_fast()
        else:
            self.fail(f'Unknown test kind: {self.kind}')

    def _reset_oauth2_state(self):
        """Reset singleton caches so each subTest gets a clean OAuth2 state."""
        # Clear AuthSourceRegistry singleton instances.
        AuthSourceRegistry._objects = dict()

        # Clear per-app cache of instantiated auth sources.
        with self.app.app_context():
            cached = getattr(current_app, '_pgadmin_auth_sources', None)
            if isinstance(cached, dict):
                cached.clear()
            else:
                setattr(current_app, '_pgadmin_auth_sources', {})

        # Clear OAuth2Authentication class-level caches.
        from pgadmin.authenticate.oauth2 import OAuth2Authentication
        OAuth2Authentication.oauth2_clients = {}
        OAuth2Authentication.oauth2_config = {}

    def _assert_oauth2_session_logged_in(self):
        with self.tester.session_transaction() as sess:
            asm = sess.get('auth_source_manager')
            self.assertIsNotNone(asm)
            self.assertEqual(asm.get('current_source'), OAUTH2)

    def _assert_oauth2_session_not_logged_in(self):
        with self.tester.session_transaction() as sess:
            asm = sess.get('auth_source_manager')
            self.assertTrue(asm is None or asm == {})

    def _test_external_authentication(self, provider):
        """Ensure the user is redirected to an external URL."""
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        def _fake_authenticate(self, _form):
            self.oauth2_current_client = provider
            return False, redirect('https://example.com/')

        with patch.object(
                OAuth2Authentication, 'authenticate', new=_fake_authenticate
        ):
            try:
                self.tester.login(
                    email=None, password=None,
                    _follow_redirects=True,
                    headers=None,
                    extra_form_data=dict(oauth2_button=provider)
                )
            except Exception as e:
                self.assertEqual(
                    'Following external redirects is not supported.',
                    str(e)
                )

    def _assert_oauth2_user_role(self, username, expected_role):
        """Check that the OAuth2 user has exactly the expected role."""
        from pgadmin.model import User
        with self.app.app_context():
            user = User.query.filter_by(
                username=username, auth_source=OAUTH2).first()
            self.assertIsNotNone(user)
            self.assertEqual([r.name for r in user.roles], [expected_role])

    def _test_oauth2_role_claim_rejected_login(
            self, provider, profile, id_token_claims):
        """The role claim does not decide who may log in: a user rejected
        by OAUTH2_ADDITIONAL_CLAIMS is not created with the default role."""
        from pgadmin.model import User
        self._test_oauth2_login_failure(provider, profile, id_token_claims)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(
                username=profile['email'], auth_source=OAUTH2).first())

    def _test_oauth2_role_claim_removed(self, provider, profile):
        """A user who loses the claim value loses the role at next login."""
        self._test_oauth2_login_success(
            provider, profile, {'groups': ['pgadmin-admins']},
            expected_role='Administrator'
        )
        self.tester.logout()
        self._test_oauth2_login_success(
            provider, profile, {'groups': []}, expected_role='User'
        )

    def _test_oauth2_login_success(
            self, provider, profile, id_token_claims=None,
            expected_server_groups=None, expected_role=None
    ):
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        def _fake_authenticate(self, _form):
            self.oauth2_current_client = provider
            # Important: AuthSourceManager may be constructed with a dict
            # form for oauth2_button flows, so avoid returning a username.
            return True, None

        def _fake_get_user_profile(self):
            if id_token_claims is not None:
                from flask import session
                session['oauth2_token'] = {
                    'access_token': 'test-access-token',
                    'id_token': 'mock.jwt.token',
                    'token_type': 'Bearer',
                    'userinfo': id_token_claims
                }
            return profile

        with patch.object(
            OAuth2Authentication, 'authenticate', new=_fake_authenticate
        ), patch.object(
            OAuth2Authentication, 'get_user_profile',
            new=_fake_get_user_profile
        ):
            res = self.tester.login(
                email=None, password=None,
                _follow_redirects=True,
                headers=None,
                extra_form_data=dict(oauth2_button=provider)
            )
        self.assertEqual(res.status_code, 200)
        self._assert_oauth2_session_logged_in()
        with self.tester.session_transaction() as sess:
            if expected_server_groups is None:
                self.assertNotIn('oauth2_server_group_claims', sess)
            else:
                self.assertEqual(
                    sess.get('oauth2_server_group_claims'),
                    expected_server_groups
                )
        if expected_role is not None:
            self._assert_oauth2_user_role(profile['email'], expected_role)

    def _test_oauth2_login_failure(
            self, provider, profile, id_token_claims=None
    ):
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        def _fake_authenticate(self, _form):
            self.oauth2_current_client = provider
            return True, None

        def _fake_get_user_profile(self):
            if id_token_claims is not None:
                from flask import session
                session['oauth2_token'] = {
                    'access_token': 'test-access-token',
                    'id_token': 'mock.jwt.token',
                    'token_type': 'Bearer',
                    'userinfo': id_token_claims
                }
            return profile

        with patch.object(
            OAuth2Authentication, 'authenticate', new=_fake_authenticate
        ), patch.object(
            OAuth2Authentication, 'get_user_profile',
            new=_fake_get_user_profile
        ):
            res = self.tester.login(
                email=None, password=None,
                _follow_redirects=True,
                headers=None,
                extra_form_data=dict(oauth2_button=provider)
            )
        self.assertEqual(res.status_code, 200)
        self._assert_oauth2_session_not_logged_in()
        with self.tester.session_transaction() as sess:
            self.assertNotIn('oauth2_server_group_claims', sess)

    def _test_oauth2_authentication_with_pkce(self):
        """
        Ensure that when PKCE parameters are configured, they are passed
        to the OAuth client registration as part of client_kwargs, and that
        the default client_kwargs is correctly included.

        The default verify value is the CA bundle from get_ca_file(),
        falling back to True when there is none.
        """

        for ca_file, expected_verify in (
            ('/path/to/ca-bundle.pem', '/path/to/ca-bundle.pem'),
            (None, True),
        ):
            with patch(
                'pgadmin.authenticate.oauth2.OAuth.register'
            ) as mock_register, patch(
                'pgadmin.authenticate.oauth2.get_ca_file',
                return_value=ca_file
            ):
                from pgadmin.authenticate.oauth2 import \
                    OAuth2Authentication

                OAuth2Authentication()

                kwargs = self._get_register_kwargs(
                    mock_register, 'keycloak-pkce')
                client_kwargs = kwargs.get('client_kwargs', {})

                # Check that PKCE and default client_kwargs are included
                self.assertEqual(
                    client_kwargs.get('code_challenge_method'), 'S256')
                self.assertEqual(
                    client_kwargs.get('response_type'), 'code')
                self.assertEqual(
                    client_kwargs.get('scope'), 'openid email profile')
                self.assertEqual(
                    client_kwargs.get('verify'), expected_verify)

    def _test_public_client_pkce_registration(self):
        """Public clients without a secret must set token auth to none."""

        with patch(
            'pgadmin.authenticate.oauth2.OAuth.register'
        ) as mock_register:
            from pgadmin.authenticate.oauth2 import OAuth2Authentication

            OAuth2Authentication()

            kwargs = self._get_register_kwargs(mock_register, 'public-pkce')

            self.assertEqual(kwargs.get('token_endpoint_auth_method'), 'none')
            self.assertIsNone(kwargs.get('client_secret'))

            client_kwargs = kwargs.get('client_kwargs', {})
            self.assertEqual(
                client_kwargs.get('code_challenge_method'), 'S256')
            self.assertEqual(
                client_kwargs.get('response_type'), 'code')

    def _test_confidential_client_registration_unchanged(self):
        """
        Confidential clients must preserve existing registration
        behavior.
        """

        with patch(
            'pgadmin.authenticate.oauth2.OAuth.register'
        ) as mock_register:
            from pgadmin.authenticate.oauth2 import OAuth2Authentication

            OAuth2Authentication()

            kwargs = self._get_register_kwargs(mock_register, 'github')
            self.assertNotIn('token_endpoint_auth_method', kwargs)
            self.assertEqual(kwargs.get('client_secret'), 'testclientsec')

    def _test_public_client_missing_pkce_fails_fast(self):
        """Public client configuration without PKCE must raise an error."""

        # Override config for this scenario only.
        app_config.OAUTH2_CONFIG = [{
            'OAUTH2_NAME': 'invalid-public',
            'OAUTH2_DISPLAY_NAME': 'Invalid Public',
            'OAUTH2_CLIENT_ID': 'testclientid',
            'OAUTH2_CLIENT_SECRET': None,
            'OAUTH2_TOKEN_URL': 'https://invalid.example/token',
            'OAUTH2_AUTHORIZATION_URL': 'https://invalid.example/auth',
            'OAUTH2_API_BASE_URL': 'https://invalid.example/',
            'OAUTH2_USERINFO_ENDPOINT': 'userinfo',
            'OAUTH2_SCOPE': 'openid email profile',
        }]

        with patch(
            'pgadmin.authenticate.oauth2.OAuth.register'
        ) as mock_register:
            from pgadmin.authenticate.oauth2 import OAuth2Authentication

            with self.assertRaises(ValueError) as cm:
                OAuth2Authentication()

            self.assertIn('invalid-public', str(cm.exception))
            self.assertIn('OAUTH2_CLIENT_SECRET', str(cm.exception))
            self.assertIn('OAUTH2_CHALLENGE_METHOD', str(cm.exception))
            self.assertIn('OAUTH2_RESPONSE_TYPE', str(cm.exception))
            mock_register.assert_not_called()

    def _test_oidc_get_user_profile_skip_userinfo(self, provider):
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        with self.app.test_request_context('/'):
            oauth = OAuth2Authentication()
            oauth.oauth2_current_client = provider

            claims = {'email': 'oidc-skip@example.com', 'sub': 'abc'}

            client = MagicMock()
            client.authorize_access_token = MagicMock(return_value={
                'access_token': 't',
                'id_token': 'mock.jwt.token',
                'token_type': 'Bearer',
                'userinfo': claims
            })
            client.get = MagicMock(side_effect=AssertionError(
                'userinfo endpoint should not be called'))

            OAuth2Authentication.oauth2_clients[provider] = client
            profile = oauth.get_user_profile()
            self.assertEqual(profile.get('email'), 'oidc-skip@example.com')
            client.get.assert_not_called()

    def _test_oidc_get_user_profile_server_group_userinfo(self, provider):
        """The ID token has the standard claims but not the server group
        claim, so userinfo must still be fetched."""
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        with self.app.test_request_context('/'):
            oauth = OAuth2Authentication()
            oauth.oauth2_current_client = provider

            client = MagicMock()
            client.authorize_access_token = MagicMock(return_value={
                'access_token': 't',
                'id_token': 'mock.jwt.token',
                'token_type': 'Bearer',
                'userinfo': {'email': 'oidc@example.com', 'sub': 'abc'}
            })

            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            resp.json = MagicMock(return_value={
                'email': 'oidc@example.com',
                'pgadmin_server_groups': ['Reporting']
            })
            client.get = MagicMock(return_value=resp)

            OAuth2Authentication.oauth2_clients[provider] = client
            profile = oauth.get_user_profile()
            self.assertEqual(profile.get('pgadmin_server_groups'),
                             ['Reporting'])
            client.get.assert_called_once()

    def _test_oidc_get_user_profile_role_claim_userinfo(self, provider):
        """The ID token has the standard claims but not the role claim, so
        userinfo must still be fetched."""
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        with self.app.test_request_context('/'):
            oauth = OAuth2Authentication()
            oauth.oauth2_current_client = provider

            client = MagicMock()
            client.authorize_access_token = MagicMock(return_value={
                'access_token': 't',
                'id_token': 'mock.jwt.token',
                'token_type': 'Bearer',
                'userinfo': {'email': 'oidc@example.com', 'sub': 'abc'}
            })

            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            resp.json = MagicMock(return_value={
                'email': 'oidc@example.com',
                'groups': ['pgadmin-admins']
            })
            client.get = MagicMock(return_value=resp)

            OAuth2Authentication.oauth2_clients[provider] = client
            profile = oauth.get_user_profile()
            self.assertEqual(profile.get('groups'), ['pgadmin-admins'])
            client.get.assert_called_once()

    def _test_oidc_get_user_profile_calls_userinfo(self, provider):
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        with self.app.test_request_context('/'):
            oauth = OAuth2Authentication()
            oauth.oauth2_current_client = provider

            client = MagicMock()
            client.authorize_access_token = MagicMock(return_value={
                'access_token': 't',
                'token_type': 'Bearer',
                'userinfo': {}
            })

            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            resp.json = MagicMock(
                return_value={'email': 'userinfo@example.com'}
            )
            client.get = MagicMock(return_value=resp)

            OAuth2Authentication.oauth2_clients[provider] = client
            profile = oauth.get_user_profile()
            self.assertEqual(profile.get('email'), 'userinfo@example.com')
            client.get.assert_called_once()

    def _test_workload_identity_registration(self):
        """Workload identity must register without client secret or PKCE."""

        app_config.OAUTH2_CONFIG = [{
            'OAUTH2_NAME': 'workload-identity',
            'OAUTH2_DISPLAY_NAME': 'Workload Identity',
            'OAUTH2_CLIENT_ID': 'testclientid',
            'OAUTH2_CLIENT_SECRET': None,
            'OAUTH2_CLIENT_AUTH_METHOD': 'workload_identity',
            'OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE': (
                '/var/run/secrets/tokens/oidc'
            ),
            'OAUTH2_TOKEN_URL': 'https://entra.example/token',
            'OAUTH2_AUTHORIZATION_URL': 'https://entra.example/auth',
            'OAUTH2_SCOPE': 'openid email profile',
            'OAUTH2_SERVER_METADATA_URL':
                'https://entra.example/.well-known/openid-configuration',
        }]

        with patch(
            'pgadmin.authenticate.oauth2.OAuth.register'
        ) as mock_register, patch(
            'pgadmin.authenticate.oauth2.os.path.isfile', return_value=True
        ):
            from pgadmin.authenticate.oauth2 import OAuth2Authentication

            OAuth2Authentication()

            kwargs = self._get_register_kwargs(
                mock_register, 'workload-identity'
            )
            self.assertEqual(kwargs.get('token_endpoint_auth_method'), 'none')
            self.assertIsNone(kwargs.get('client_secret'))

            client_kwargs = kwargs.get('client_kwargs', {})
            self.assertNotIn('code_challenge_method', client_kwargs)
            self.assertNotIn('response_type', client_kwargs)

    def _test_workload_identity_client_assertion(self):
        """Token exchange must include client_assertion fields."""

        app_config.OAUTH2_CONFIG = [{
            'OAUTH2_NAME': 'workload-identity',
            'OAUTH2_DISPLAY_NAME': 'Workload Identity',
            'OAUTH2_CLIENT_ID': 'testclientid',
            'OAUTH2_CLIENT_SECRET': None,
            'OAUTH2_CLIENT_AUTH_METHOD': 'workload_identity',
            'OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE': (
                '/var/run/secrets/tokens/oidc'
            ),
            'OAUTH2_TOKEN_URL': 'https://entra.example/token',
            'OAUTH2_AUTHORIZATION_URL': 'https://entra.example/auth',
            'OAUTH2_SCOPE': 'openid email profile',
            'OAUTH2_SERVER_METADATA_URL':
                'https://entra.example/.well-known/openid-configuration',
        }]

        client = MagicMock()
        client.authorize_access_token = MagicMock(return_value={
            'access_token': 't',
            'token_type': 'Bearer',
            'userinfo': {'email': 'wi@example.com', 'sub': 'abc'}
        })

        with patch(
            'pgadmin.authenticate.oauth2.OAuth.register', return_value=client
        ), patch(
            'pgadmin.authenticate.oauth2.os.path.isfile', return_value=True
        ), patch(
            'builtins.open', mock_open(read_data='projected.jwt.token\n')
        ):
            from pgadmin.authenticate.oauth2 import OAuth2Authentication

            with self.app.test_request_context('/'):
                oauth = OAuth2Authentication()
                oauth.oauth2_current_client = 'workload-identity'

                profile = oauth.get_user_profile()
                self.assertEqual(profile.get('email'), 'wi@example.com')

        client.authorize_access_token.assert_called_once_with(
            client_assertion_type=(
                'urn:ietf:params:oauth:client-assertion-type:jwt-bearer'
            ),
            client_assertion='projected.jwt.token'
        )

    def _test_workload_identity_missing_token_file_fails_fast(self):
        """Workload identity must fail fast if token file missing."""

        app_config.OAUTH2_CONFIG = [{
            'OAUTH2_NAME': 'workload-identity',
            'OAUTH2_DISPLAY_NAME': 'Workload Identity',
            'OAUTH2_CLIENT_ID': 'testclientid',
            'OAUTH2_CLIENT_SECRET': None,
            'OAUTH2_CLIENT_AUTH_METHOD': 'workload_identity',
            'OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE': '/does/not/exist',
            'OAUTH2_TOKEN_URL': 'https://entra.example/token',
            'OAUTH2_AUTHORIZATION_URL': 'https://entra.example/auth',
            'OAUTH2_SCOPE': 'openid email profile',
        }]

        with patch(
            'pgadmin.authenticate.oauth2.OAuth.register'
        ) as mock_register, patch(
            'pgadmin.authenticate.oauth2.os.path.isfile', return_value=False
        ):
            from pgadmin.authenticate.oauth2 import OAuth2Authentication

            with self.assertRaises(ValueError) as cm:
                OAuth2Authentication()

            self.assertIn('workload_identity', str(cm.exception))
            self.assertIn('OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE',
                          str(cm.exception))
            mock_register.assert_not_called()

    def _test_oauth2_button_keeps_language(self, provider):
        """The language picked on the login page survives the redirect to
        the provider, so the callback can save it (issue #5692)."""
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        def _fake_authenticate(self, _form):
            self.oauth2_current_client = provider
            return False, redirect('https://example.com/')

        with patch.object(
            OAuth2Authentication, 'authenticate', new=_fake_authenticate
        ):
            res = self.tester.login(
                email=None, password=None,
                _follow_redirects=False,
                headers=None,
                extra_form_data=dict(oauth2_button=provider,
                                     language='ja')
            )

        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.headers['Location'], 'https://example.com/')
        with self.tester.session_transaction() as sess:
            language = sess.pop('oauth2_login_language', None)
            # Later tests share this client and expect English.
            sess.pop('PGADMIN_LANGUAGE', None)
        self.assertEqual(language, 'ja')

    def _test_session_state_after_redirect(self, provider):
        """After OAuth2 button login redirects, session must hold the
        provider name only — NOT a live AuthSourceManager instance.

        Positive: session['oauth2_current_client'] == provider.
        Negative: session['auth_obj'] absent (live object eliminated).
        """
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        def _fake_authenticate(self, _form):
            self.oauth2_current_client = provider
            return False, redirect('https://example.com/')

        with patch.object(
            OAuth2Authentication, 'authenticate', new=_fake_authenticate
        ):
            try:
                self.tester.login(
                    email=None, password=None,
                    _follow_redirects=True,
                    headers=None,
                    extra_form_data=dict(oauth2_button=provider)
                )
            except Exception as e:
                # External-redirect follow fails in the test client; that's
                # fine, we only care about server-side session state.
                self.assertEqual(
                    'Following external redirects is not supported.',
                    str(e)
                )

        with self.tester.session_transaction() as sess:
            # Negative — live AuthSourceManager must NOT be in session.
            self.assertNotIn(
                'auth_obj', sess,
                "session['auth_obj'] should be absent after the refactor; "
                "live class instances must not be persisted in the session.")
            # Positive — minimal state (provider name) IS persisted.
            self.assertEqual(
                sess.get('oauth2_current_client'), provider,
                "Expected session['oauth2_current_client']=%r" % provider)

    def _test_oauth2_button_while_logged_in(self, provider):
        """A user logged in internally who submits the OAuth2 button keeps
        their auth_source_manager until the new login succeeds: setting it
        to None broke every following request (#10733).
        """
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        app_config.AUTHENTICATION_SOURCES = [INTERNAL, OAUTH2]
        utils.login_tester_account(self.tester)
        with self.tester.session_transaction() as sess:
            asm_before = sess.get('auth_source_manager')
        self.assertIsNotNone(asm_before)
        self.assertEqual(asm_before.get('current_source'), INTERNAL)

        def _fake_authenticate(self, _form):
            self.oauth2_current_client = provider
            return False, redirect('https://example.com/')

        # Post the form directly: tester.login() would replace the session
        # cookie with a fresh one when it generates a CSRF token, logging
        # the user out. The CSRF header is sent from tester.csrf_token.
        with patch.object(
            OAuth2Authentication, 'authenticate', new=_fake_authenticate
        ):
            res = self.tester.post(
                '/authenticate/login',
                data=dict(oauth2_button=provider)
            )
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.headers.get('Location'), 'https://example.com/')

        with self.tester.session_transaction() as sess:
            self.assertEqual(sess.get('auth_source_manager'), asm_before)

        res = self.tester.get('/browser/')
        self.assertEqual(res.status_code, 200)

    def _test_oauth2_callback_missing_provider_state(self):
        """OAuth2 callback must redirect gracefully when provider state is
        missing from the session (e.g., session expired between login and
        callback). Must NOT raise KeyError or 500.
        """
        # Ensure the provider state is absent.
        with self.tester.session_transaction() as sess:
            sess.pop('oauth2_current_client', None)
            sess.pop('auth_obj', None)

        # Hit the OAuth2 authorize callback directly.
        res = self.tester.get('/oauth2/authorize',
                              follow_redirects=False)

        # Negative — must NOT 500. The callback should redirect (to the
        # logout/error page) instead of crashing with KeyError.
        self.assertNotEqual(
            res.status_code, 500,
            "Callback must handle missing provider state gracefully, "
            "not raise (got status %d)" % res.status_code)
        # Allow a redirect (302) or a 4xx error response — anything except
        # an unhandled exception.
        self.assertLess(res.status_code, 500)

    def _test_oauth2_callback_failure_clears_logout_url(self, provider):
        """A failed OAuth2 callback must drop any logout URL already stored
        in the session, since get_user_profile() stores it before the login
        can fail, and a later logout would otherwise redirect to it.
        """
        with self.tester.session_transaction() as sess:
            sess['oauth2_current_client'] = provider
            sess['oauth2_logout_url'] = 'https://idp.example.com/logout'

        with patch('pgadmin.authenticate.AuthSourceManager.login',
                   return_value=(False, 'Login failed')):
            res = self.tester.get('/oauth2/authorize',
                                  follow_redirects=False)

        self.assertEqual(res.status_code, 302)
        with self.tester.session_transaction() as sess:
            self.assertNotIn('oauth2_logout_url', sess)
            self.assertNotIn('oauth2_current_client', sess)
        self._assert_oauth2_session_not_logged_in()

    def _test_concurrent_callbacks_keep_own_provider(self, provider_a,
                                                     provider_b):
        """Two OAuth2 callbacks for different providers in flight at once
        must each use the provider stored in their own session (#10860).
        Both callbacks wait for each other inside get_user_profile(), so
        the second one has started before the first one carries on.
        """
        from flask import session
        from pgadmin.authenticate.oauth2 import OAuth2Authentication

        barrier = threading.Barrier(2, timeout=10)
        seen = {}
        errors = []
        statuses = []

        def _fake_get_user_profile(self):
            # The callback consumes oauth2_current_client before login(),
            # so tell the sessions apart by a key it leaves alone.
            expected = session['test_expected_provider']
            if 'oauth2_current_client' in session:
                errors.append('oauth2_current_client was not consumed')
            barrier.wait()
            seen[expected] = self.oauth2_current_client
            # No profile, so the login fails without creating a user.
            return {}

        def _callback(provider):
            try:
                client = self.app.test_client()
                with client.session_transaction() as sess:
                    sess['oauth2_current_client'] = provider
                    sess['test_expected_provider'] = provider
                res = client.get('/oauth2/authorize', follow_redirects=False)
                statuses.append(res.status_code)
            except Exception as e:
                errors.append(e)

        with patch.object(
            OAuth2Authentication, 'get_user_profile',
            new=_fake_get_user_profile
        ):
            threads = [threading.Thread(target=_callback, args=(p,))
                       for p in (provider_a, provider_b)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

        self.assertEqual(errors, [])
        # A 500 would otherwise only show up as an empty 'seen'.
        self.assertEqual(statuses, [302, 302])
        self.assertEqual(seen, {provider_a: provider_a,
                                provider_b: provider_b})

    def _test_openid_scope_without_metadata_url_fails_fast(self):
        """'openid' in OAUTH2_SCOPE without OAUTH2_SERVER_METADATA_URL must
        fail fast with actionable guidance, before any network round-trip.

        Also covers the whitespace-only metadata URL bypass and proves the
        check does not false-positive when the metadata URL is set.
        """
        app_config.OAUTH2_CONFIG = [{
            'OAUTH2_NAME': 'oidc-no-metadata',
            'OAUTH2_DISPLAY_NAME': 'OIDC No Metadata',
            'OAUTH2_CLIENT_ID': 'testclientid',
            'OAUTH2_CLIENT_SECRET': 'testclientsec',
            'OAUTH2_TOKEN_URL': 'https://idp.example/token',
            'OAUTH2_AUTHORIZATION_URL': 'https://idp.example/auth',
            'OAUTH2_API_BASE_URL': 'https://idp.example/',
            'OAUTH2_SCOPE': 'openid email profile',
            # OAUTH2_SERVER_METADATA_URL deliberately omitted.
        }]

        with patch('pgadmin.authenticate.oauth2.OAuth.register'):
            from pgadmin.authenticate.oauth2 import OAuth2Authentication
            auth = OAuth2Authentication()

        provider_name = 'oidc-no-metadata'

        # The client must never be touched — the pre-flight raises first.
        client = MagicMock()

        with self.app.test_request_context():
            # (a) Metadata URL entirely absent -> RuntimeError.
            provider = {
                'OAUTH2_SCOPE': 'openid email profile',
            }
            with self.assertRaises(RuntimeError) as cm:
                auth._authorize_access_token(provider_name, provider, client)
            msg = str(cm.exception)
            self.assertIn('OAUTH2_SERVER_METADATA_URL', msg)
            self.assertIn(provider_name, msg)

            # (b) Whitespace-only metadata URL must be treated as missing.
            provider = {
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL': '   ',
            }
            with self.assertRaises(RuntimeError):
                auth._authorize_access_token(provider_name, provider, client)

            client.authorize_access_token.assert_not_called()

            # (c) No false-positive: metadata URL set -> pre-flight passes
            # and the call proceeds to the (mocked) client.
            provider = {
                'OAUTH2_SCOPE': 'openid email profile',
                'OAUTH2_SERVER_METADATA_URL':
                    'https://idp.example/.well-known/openid-configuration',
            }
            auth._authorize_access_token(provider_name, provider, client)
            client.authorize_access_token.assert_called_once()

            # (d) No false-positive: 'openid' absent -> pre-flight skipped
            # even without a metadata URL.
            client.reset_mock()
            provider = {'OAUTH2_SCOPE': 'email profile'}
            auth._authorize_access_token(provider_name, provider, client)
            client.authorize_access_token.assert_called_once()

    def tearDown(self):
        self.tester.logout()

    @classmethod
    def tearDownClass(cls):
        """
        We need to again login the test client as soon as test scenarios
        finishes.
        """
        cls.tester.logout()
        app_config.AUTHENTICATION_SOURCES = [INTERNAL]
        app_config.PGADMIN_EXTERNAL_AUTH_SOURCE = INTERNAL
        app.PGADMIN_EXTERNAL_AUTH_SOURCE = INTERNAL
        utils.login_tester_account(cls.tester)
