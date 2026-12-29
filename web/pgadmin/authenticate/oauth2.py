##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""A blueprint module implementing the Oauth2 authentication."""

import config
import copy
import os
import secrets

from authlib.integrations.flask_client import OAuth
from authlib.integrations.flask_client.apps import FlaskOAuth2App
from authlib.integrations.requests_client import OAuth2Session
from flask import current_app, url_for, session, request, \
    redirect, Flask, flash, Response, g
from markupsafe import escape
from flask_babel import gettext
from flask_security import login_user, current_user
from flask_security.utils import logout_user

from pgadmin.authenticate.internal import BaseAuthentication
from pgadmin.model import Role, User
from pgadmin.tools.user_management import create_user
from pgadmin.utils.constants import OAUTH2, MessageType
from pgadmin.utils import PgAdminModule, get_safe_post_login_redirect, \
    get_safe_post_logout_redirect
from pgadmin.utils.ajax import make_json_response
from pgadmin.utils.csrf import pgCSRFProtect
from pgadmin.utils.tls import get_ca_file
from pgadmin.utils.tls_requests import mount_tls_adapter
from pgadmin.model import db
from pgadmin.user_login_check import pga_login_required

OAUTH2_LOGOUT = 'oauth2.logout'
OAUTH2_AUTHORIZE = 'oauth2.authorize'
OAUTH2_RENEW = 'oauth2.renew'
OAUTH2_RENEWED = 'oauth2.renewed'

# OAuth2 settings that legitimately live at the top level of the
# configuration. Every other OAUTH2_* setting belongs *inside* an entry
# of the OAUTH2_CONFIG list and is ignored if set at the top level.
_TOP_LEVEL_OAUTH2_SETTINGS = {'OAUTH2_CONFIG', 'OAUTH2_AUTO_CREATE_USER',
                              'OAUTH2_AUTO_LOGIN'}


def get_auto_login_provider():
    """
    Return the name of the OAuth2 provider that users should be sent to
    without seeing the login page, or None if auto-login does not apply.

    Auto-login only applies when OAUTH2_AUTO_LOGIN is enabled, OAuth2 is the
    only authentication source, and exactly one provider is configured, as
    otherwise the user has a choice to make on the login page.
    """
    if not getattr(config, 'OAUTH2_AUTO_LOGIN', False):
        return None
    if config.AUTHENTICATION_SOURCES != [OAUTH2]:
        return None
    if len(config.OAUTH2_CONFIG) != 1:
        return None
    return config.OAUTH2_CONFIG[0].get('OAUTH2_NAME')


def auto_login_redirect():
    """
    Return a redirect to the OAuth2 provider's authorisation endpoint if the
    login page should be skipped for this request, or None to show it.

    The login page is still shown when there are flashed messages waiting
    to be displayed (for example a failed login or a logout, which would
    otherwise loop straight back to the provider), and when the request has
    a no_auto_login query parameter, so an administrator can always reach it.
    """
    provider = get_auto_login_provider()
    if provider is None or request.method != 'GET' or \
            session.get('_flashes') or 'no_auto_login' in request.args:
        return None

    from pgadmin.authenticate import get_auth_sources
    client = get_auth_sources(OAUTH2).oauth2_clients.get(provider)
    if client is None:
        return None

    try:
        response = client.authorize_redirect(
            url_for(OAUTH2_AUTHORIZE, _external=True))
    except Exception as e:
        current_app.logger.exception(
            'OAuth2 auto-login to provider "%s" failed: %s', provider, e)
        return None

    # The /authorize callback reads the provider from the session, and
    # the language of a button login only if one started this callback.
    session['oauth2_current_client'] = provider
    session.pop('oauth2_login_language', None)
    return response


def warn_on_misplaced_oauth2_config(app):
    """Warn when per-provider OAuth2 settings have been supplied as
    top-level configuration variables instead of inside an OAUTH2_CONFIG
    entry.

    pgAdmin only reads provider settings from the OAUTH2_CONFIG list, so
    values such as a top-level OAUTH2_CLIENT_ID or OAUTH2_SSL_CERT_VERIFICATION
    are silently ignored. This is an easy trap in container deployments:
    every other setting is configured as PGADMIN_CONFIG_<KEY>, so it is
    natural to assume PGADMIN_CONFIG_OAUTH2_CLIENT_ID and friends will work
    the same way, when in fact OAuth2 must be configured through a single
    PGADMIN_CONFIG_OAUTH2_CONFIG holding the provider list. Surfacing this
    loudly turns a silent misconfiguration into a diagnosable one (see
    issue #10053).
    """
    misplaced = sorted(
        key for key in dir(config)
        if key.startswith('OAUTH2_') and
        key not in _TOP_LEVEL_OAUTH2_SETTINGS
    )
    if not misplaced:
        return

    # If at least one provider is actually configured in OAUTH2_CONFIG we
    # assume the deployment knows what it is doing and stay quiet, even if
    # some stray top-level keys are also present.
    providers_configured = any(
        isinstance(provider, dict) and provider.get('OAUTH2_NAME')
        for provider in (getattr(config, 'OAUTH2_CONFIG', None) or [])
    )
    if providers_configured:
        return

    app.logger.warning(
        "OAuth2: the following settings are defined at the top level of the "
        "configuration but pgAdmin reads OAuth2 provider settings only from "
        "the OAUTH2_CONFIG list, so they are being ignored: %s. If you are "
        "configuring OAuth2 through individual PGADMIN_CONFIG_OAUTH2_* "
        "environment variables, this will not work; configure a single "
        "PGADMIN_CONFIG_OAUTH2_CONFIG holding the provider list instead, "
        "e.g. PGADMIN_CONFIG_OAUTH2_CONFIG='[{\"OAUTH2_NAME\": \"...\", "
        "\"OAUTH2_CLIENT_ID\": \"...\"}]'. See the OAuth2 documentation for "
        "details.",
        ", ".join(misplaced)
    )


class Oauth2Module(PgAdminModule):
    def register(self, app, options):
        # Do not look for the sub_modules,
        # instead call blueprint.register(...) directly
        super().register(app, options)

    def get_exposed_url_endpoints(self):
        return [OAUTH2_AUTHORIZE,
                OAUTH2_LOGOUT,
                OAUTH2_RENEW,
                OAUTH2_RENEWED]


def init_app(app):
    MODULE_NAME = 'oauth2'

    blueprint = Oauth2Module(MODULE_NAME, __name__, static_url_path='')

    @blueprint.route('/authorize', endpoint="authorize",
                     methods=['GET', 'POST'])
    @pgCSRFProtect.exempt
    def oauth_authorize():
        # Reconstruct the minimal AuthSourceManager state from the session.
        # The previous design stored a live AuthSourceManager instance,
        # which required serializable-anything session storage and
        # presented a deserialization vector. Now we persist only the
        # OAuth2 provider name and re-look-up the auth-source from
        # current_app's registry.
        from pgadmin.authenticate import AuthSourceManager, get_auth_sources
        # Consumed here, so a callback that fails before login() returns
        # leaves no provider context for another outstanding callback.
        oauth2_client = session.pop('oauth2_current_client', None)
        login_language = session.pop('oauth2_login_language', None)
        if not oauth2_client:
            current_app.logger.warning(
                "OAuth2 callback received without provider context; "
                "session may have expired between login and callback")
            flash(gettext("Login session expired. Please try again."),
                  MessageType.ERROR)
            return redirect(get_safe_post_logout_redirect())

        # The registered source is shared by every request in the process,
        # so give this callback its own copy bound to the provider in its
        # session; setting the provider on the shared instance would let
        # concurrent callbacks for different providers use each other's.
        oauth2_source = get_auth_sources(OAUTH2).for_provider(oauth2_client)

        auth_obj = AuthSourceManager({}, [OAUTH2])
        auth_obj.set_source(oauth2_source)
        auth_obj.set_current_source(oauth2_source.get_source_name())

        # Set only by oauth_renew(): this callback renews the login of the
        # user who is signed in, and must not switch to another user.
        renew_user = session.pop('oauth2_renew_user', None)
        pass_enc_key = session.get('pass_enc_key')
        # For register_language(): this callback has no login form.
        if renew_user is None:
            g.oauth2_login_language = login_language
        else:
            g.relogin = True

        try:
            status, msg = auth_obj.login()
        except Exception:
            # login() replaces the key before it can fail; a renewal that
            # fails must not leave the session's connections without it.
            if renew_user is not None and pass_enc_key is not None:
                session['pass_enc_key'] = pass_enc_key
            raise
        if status and renew_user is not None and (
                not current_user.is_authenticated or
                current_user.id != renew_user):
            status, msg = False, gettext(
                'The login was renewed as a different user.')
        if status:
            session['auth_source_manager'] = auth_obj.as_dict()
            if renew_user is not None:
                # Keep the key of the connections the session holds.
                if pass_enc_key is not None:
                    session['pass_enc_key'] = pass_enc_key
                return redirect(url_for(OAUTH2_RENEWED))
            return redirect(get_safe_post_login_redirect())
        # get_user_profile() and login() may already have stored the
        # provider's identity, such as another user's on a renewal; don't
        # leave it in the session after the logout.
        for key in ('oauth2_logout_url', 'oauth2_token', 'pass_enc_key',
                    'oauth2_provider', 'oauth2_server_group_claims'):
            session.pop(key, None)
        logout_user()
        flash(msg, MessageType.ERROR)
        return redirect(get_safe_post_login_redirect())

    @blueprint.route('/renew', endpoint="renew", methods=['GET'])
    @pga_login_required
    def oauth_renew():
        '''Renew the pgAdmin login through the OAuth2 provider the user
        logged in with. The connect dialogs open it in a pop-up when the
        identity provider needs the user to sign in again.'''
        from pgadmin.authenticate import get_auth_sources
        provider = session.get('oauth2_provider')
        oauth2_source = get_auth_sources(OAUTH2)
        client = getattr(oauth2_source, 'oauth2_clients', {}).get(
            provider) if provider else None
        if client is None:
            return make_json_response(
                success=0, status=400,
                errormsg=gettext(
                    'Your pgAdmin login did not use an OAuth2 provider '
                    'that is still configured, so it cannot be renewed '
                    'here. Log out of pgAdmin and log in again.'))

        response = client.authorize_redirect(
            url_for(OAUTH2_AUTHORIZE, _external=True))
        # The /authorize callback reads the provider and the user to renew
        # from the session.
        session['oauth2_current_client'] = provider
        session['oauth2_renew_user'] = current_user.id
        return response

    @blueprint.route('/renewed', endpoint="renewed", methods=['GET'])
    @pga_login_required
    def oauth_renewed():
        '''Where the renewal pop-up ends: the dialog that opened it sees
        this page and retries the connection.'''
        return Response(
            '<!DOCTYPE html><html><head><meta charset="utf-8">'
            '<title>pgAdmin</title></head><body><p>{0}</p></body></html>'
            .format(escape(gettext(
                'Your pgAdmin login has been renewed. You can close this '
                'window.'))),
            mimetype='text/html',
            headers={'Cache-Control': 'no-store'})

    @blueprint.route('/logout', endpoint="logout",
                     methods=['GET', 'POST'])
    @pgCSRFProtect.exempt
    def oauth_logout():
        logout_url = None
        # A failed login leaves no token.
        id_token = session.get('oauth2_token', {}).get('id_token')
        if 'oauth2_logout_url' in session:
            logout_url = session['oauth2_logout_url']

        if not current_user.is_authenticated:
            return redirect(get_safe_post_logout_redirect())

        # Logout the user first to avoid crypt key issue while
        # cancelling existing query tool transactions
        logout_user()
        for key in list(session.keys()):
            session.pop(key)

        # With auto-login on, the login page would otherwise send the user
        # straight back to the provider. A pending message stops that, so
        # they see that they have logged out and can choose to log in again.
        if get_auto_login_provider() is not None:
            flash(gettext('You have been logged out.'), MessageType.INFO)

        if logout_url:
            return redirect(logout_url.format(
                redirect_uri=request.url_root,
                id_token=id_token))
        return redirect(get_safe_post_logout_redirect())

    app.register_blueprint(blueprint)
    app.login_manager.logout_view = OAUTH2_LOGOUT

    warn_on_misplaced_oauth2_config(app)


class _TLSOAuth2Session(OAuth2Session):
    """An authlib OAuth2 session that honours TLS_MIN_VERSION and
    TLS_GROUPS."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        mount_tls_adapter(self)


class _TLSOAuth2App(FlaskOAuth2App):
    """The remote app class authlib registers, using _TLSOAuth2Session for
    every request (discovery, token exchange, refresh and userinfo)."""
    client_cls = _TLSOAuth2Session


class OAuth2Authentication(BaseAuthentication):
    """OAuth Authentication Class"""

    LOGOUT_VIEW = OAUTH2_LOGOUT

    oauth_obj = OAuth(Flask(__name__))
    oauth2_clients = {}
    oauth2_config = {}
    email_keys = ['mail', 'email']

    _WORKLOAD_IDENTITY_ASSERTION_TYPE = (
        'urn:ietf:params:oauth:client-assertion-type:jwt-bearer'
    )

    def __init__(self):
        # Selected provider name. It stays None on the shared instance; an
        # OAuth2 callback sets it on its own copy (see for_provider()).
        self.oauth2_current_client = None

        for oauth2_config in config.OAUTH2_CONFIG:

            provider_name = oauth2_config.get('OAUTH2_NAME', '<unknown>')

            client_auth_method = oauth2_config.get(
                'OAUTH2_CLIENT_AUTH_METHOD', 'client_secret'
            )
            if not isinstance(client_auth_method, str):
                client_auth_method = 'client_secret'
            client_auth_method = client_auth_method.strip().lower()
            is_workload_identity = (client_auth_method == 'workload_identity')

            OAuth2Authentication.oauth2_config[
                oauth2_config['OAUTH2_NAME']] = oauth2_config

            # Build client_kwargs with defaults
            verify = oauth2_config.get('OAUTH2_SSL_CERT_VERIFICATION', True)
            if verify is True:
                # Verify against the same CA bundle as pgAdmin's other
                # outbound HTTPS requests.
                verify = get_ca_file() or True
            client_kwargs = {
                'scope': oauth2_config.get(
                    'OAUTH2_SCOPE', 'email profile'),
                'verify': verify
            }

            pkce_method = oauth2_config.get('OAUTH2_CHALLENGE_METHOD')
            pkce_response_type = oauth2_config.get('OAUTH2_RESPONSE_TYPE')
            pkce_is_configured = any(
                [
                    pkce_method is not None,
                    pkce_response_type is not None
                ]
            )

            raw_client_secret = oauth2_config.get('OAUTH2_CLIENT_SECRET')
            client_secret_is_empty = (
                raw_client_secret is None or
                (isinstance(raw_client_secret, str) and
                 raw_client_secret.strip() == '')
            )

            if is_workload_identity:
                if pkce_is_configured:
                    raise ValueError(
                        f'OAuth2 provider "{provider_name}" is configured '
                        'with OAUTH2_CLIENT_AUTH_METHOD="workload_identity" '
                        'and PKCE settings. Workload identity must not use '
                        'PKCE; remove OAUTH2_CHALLENGE_METHOD and '
                        'OAUTH2_RESPONSE_TYPE.'
                    )

                if not client_secret_is_empty:
                    raise ValueError(
                        f'OAuth2 provider "{provider_name}" is configured '
                        'with OAUTH2_CLIENT_AUTH_METHOD="workload_identity" '
                        'but also sets OAUTH2_CLIENT_SECRET. Remove the '
                        'client secret when using workload identity.'
                    )

                token_file = oauth2_config.get(
                    'OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE'
                )
                if not isinstance(token_file, str) or token_file.strip() == '':
                    raise ValueError(
                        f'OAuth2 provider "{provider_name}" is configured '
                        'with OAUTH2_CLIENT_AUTH_METHOD="workload_identity" '
                        'but OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE is missing '
                        'or empty.'
                    )

                expanded = os.path.expanduser(os.path.expandvars(token_file))
                if not os.path.isfile(expanded):
                    raise ValueError(
                        f'OAuth2 provider "{provider_name}" is configured '
                        'with OAUTH2_CLIENT_AUTH_METHOD="workload_identity" '
                        'but OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE does not '
                        'exist: '
                        f'{expanded}'
                    )

            if client_secret_is_empty and not is_workload_identity and not (
                pkce_is_configured and
                pkce_method and
                pkce_response_type == 'code'
            ):
                raise ValueError(
                    f'OAuth2 provider "{provider_name}" is configured '
                    'without OAUTH2_CLIENT_SECRET (public client). '
                    'Public clients must use Authorization Code + PKCE; set '
                    'OAUTH2_CHALLENGE_METHOD="S256" and '
                    'OAUTH2_RESPONSE_TYPE="code".'
                )

            # Preserve existing behavior for confidential clients:
            # only pass PKCE kwargs if both keys are present in config.
            if pkce_is_configured:
                client_kwargs.update({
                    'code_challenge_method': pkce_method,
                    'response_type': pkce_response_type
                })

            register_kwargs = {
                'client_cls': _TLSOAuth2App,
                'name': oauth2_config['OAUTH2_NAME'],
                'client_id': oauth2_config['OAUTH2_CLIENT_ID'],
                'client_secret': (
                    None if client_secret_is_empty else raw_client_secret
                ),
                'access_token_url': oauth2_config.get('OAUTH2_TOKEN_URL'),
                'authorize_url': oauth2_config.get('OAUTH2_AUTHORIZATION_URL'),
                'api_base_url': oauth2_config.get('OAUTH2_API_BASE_URL'),
                'client_kwargs': client_kwargs,
                'server_metadata_url': oauth2_config.get(
                    'OAUTH2_SERVER_METADATA_URL', None)
            }

            if client_secret_is_empty:
                register_kwargs['token_endpoint_auth_method'] = 'none'

            OAuth2Authentication.oauth2_clients[
                oauth2_config['OAUTH2_NAME']
            ] = OAuth2Authentication.oauth_obj.register(**register_kwargs)

    def _read_workload_identity_assertion(self, provider_name, provider):
        token_file = provider.get('OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE')
        if not isinstance(token_file, str) or token_file.strip() == '':
            raise ValueError(
                f'OAuth2 provider "{provider_name}" is configured '
                'for workload identity but '
                'OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE is missing or empty.'
            )

        expanded = os.path.expanduser(os.path.expandvars(token_file))
        if not os.path.isfile(expanded):
            raise ValueError(
                f'OAuth2 provider "{provider_name}" workload identity '
                'token file (OAUTH2_WORKLOAD_IDENTITY_TOKEN_FILE) does not '
                'exist: '
                f'{expanded}'
            )

        with open(expanded, 'r', encoding='utf-8') as fp:
            token = fp.read().strip()

        if not token:
            raise ValueError(
                f'OAuth2 provider "{provider_name}" workload identity '
                'token file is empty.'
            )

        return token

    def _authorize_access_token(self, provider_name, provider, client):
        # Pre-flight: if the provider's scope includes 'openid', the
        # OAuth server will return an id_token that pgAdmin must
        # verify. Verification requires JWKS, which Authlib fetches
        # via the discovery document. Without OAUTH2_SERVER_METADATA_URL,
        # verification fails deep inside Authlib with a cryptic
        # `Missing "jwks_uri" in metadata` error. Catch the misconfig
        # here with actionable guidance, before any network round-trip.
        scope = provider.get('OAUTH2_SCOPE') or ''
        scope_parts = scope.split() if isinstance(scope, str) else []
        metadata_url = provider.get('OAUTH2_SERVER_METADATA_URL')
        if isinstance(metadata_url, str):
            metadata_url = metadata_url.strip()
        if 'openid' in scope_parts and not metadata_url:
            guidance = gettext(
                "OAuth2 provider '%(name)s' is configured with 'openid' "
                "in OAUTH2_SCOPE but OAUTH2_SERVER_METADATA_URL is not "
                "set. pgAdmin needs the provider's OpenID Connect "
                "discovery URL to verify the id_token. Either set "
                "OAUTH2_SERVER_METADATA_URL to the discovery URL "
                "(e.g. https://<issuer>/.well-known/openid-"
                "configuration), or remove 'openid' from OAUTH2_SCOPE."
            ) % {'name': provider_name}
            current_app.logger.error(
                "OAuth2 (%s): %s", provider_name, guidance
            )
            raise RuntimeError(guidance)

        client_auth_method = provider.get(
            'OAUTH2_CLIENT_AUTH_METHOD', 'client_secret'
        )
        if isinstance(client_auth_method, str):
            client_auth_method = client_auth_method.strip().lower()
        else:
            client_auth_method = 'client_secret'

        if client_auth_method != 'workload_identity':
            return client.authorize_access_token()

        assertion = self._read_workload_identity_assertion(
            provider_name, provider
        )

        return client.authorize_access_token(
            client_assertion_type=self._WORKLOAD_IDENTITY_ASSERTION_TYPE,
            client_assertion=assertion
        )

    def for_provider(self, provider_name):
        """
        Return a copy of this source bound to the given provider, for use
        by a single request. The copy shares the class-level clients and
        configuration, but not the provider selection.
        """
        source = copy.copy(self)
        source.oauth2_current_client = provider_name
        return source

    def get_source_name(self):
        return OAUTH2

    def get_friendly_name(self):
        provider = self.oauth2_config.get(self.oauth2_current_client)
        if not provider:
            return OAUTH2
        return provider.get('OAUTH2_NAME', OAUTH2)

    def validate(self, form):
        return True, None

    def _is_oidc_provider(self):
        """
        Determine if the current provider is configured as an OIDC provider.
        Returns True if OAUTH2_SERVER_METADATA_URL is defined.
        """
        provider = self.oauth2_config.get(self.oauth2_current_client)
        if not provider:
            return False
        return 'OAUTH2_SERVER_METADATA_URL' in provider and \
            provider['OAUTH2_SERVER_METADATA_URL'] is not None

    def _get_id_token_claims(self):
        """
        Extract and return ID token claims for OIDC providers.

        In pgAdmin's Authlib integration, the token response returned by
        authorize_access_token() may include a decoded claims dict under the
        'userinfo' key (e.g. populated from the ID token).

        If those claims are not present, this returns an empty dict and the
        caller should fall back to the configured userinfo endpoint.

        Returns:
            dict: ID token claims, or empty dict if not available or
            parsing fails
        """
        if not self._is_oidc_provider():
            return {}

        token = session.get('oauth2_token')
        if not isinstance(token, dict):
            return {}

        claims = token.get('userinfo')
        if isinstance(claims, dict):
            return claims

        return {}

    def get_profile_dict(self, profile):
        """
        Returns the dictionary from profile
        whether it's a list or dictionary.
        Includes additional type checking.
        """
        if isinstance(profile, list):
            return profile[0] if profile else {}
        elif isinstance(profile, dict):
            return profile
        else:
            return {}

    def _resolve_username(self, id_token_claims, profile_dict):
        """
        Resolve username from available claims with OIDC-aware fallback.

        Resolution order:
        1. If OAUTH2_USERNAME_CLAIM is configured, use that claim from
           ID token first, then userinfo profile
        2. For OIDC providers, check in order: email, preferred_username, sub
        3. For non-OIDC providers, use email only

        Args:
            id_token_claims (dict): Claims from ID token
            profile_dict (dict): Claims from userinfo endpoint

        Returns:
            tuple: (username, email) or (None, None) if resolution fails
        """
        provider = self.oauth2_config.get(self.oauth2_current_client, {})
        username_claim = provider.get('OAUTH2_USERNAME_CLAIM')

        # Extract email from profile (backward compatibility)
        email_key = [value for value in self.email_keys
                     if value in profile_dict.keys()]
        email = profile_dict[email_key[0]] if email_key else None

        # If specific username claim is configured, look for it
        if username_claim:
            # Check ID token claims first
            if username_claim in id_token_claims:
                username = id_token_claims[username_claim]
                current_app.logger.debug(
                    f'Found username claim "{username_claim}" '
                    'in ID token')
                return username, email
            # Fall back to userinfo profile
            elif username_claim in profile_dict:
                username = profile_dict[username_claim]
                current_app.logger.debug(
                    f'Found username claim "{username_claim}" '
                    'in profile')
                return username, email
            else:
                current_app.logger.error(
                    f'Required username claim "{username_claim}" '
                    f'not found in ID token or profile')
                return None, email

        # For OIDC providers, use standard claim hierarchy
        if self._is_oidc_provider():
            # Priority 1: email (from ID token or profile)
            if 'email' in id_token_claims:
                username = id_token_claims['email']
                # Use as email if not found elsewhere
                email = email or username
                current_app.logger.debug(
                    'Using email from ID token as username')
                return username, email
            elif email:
                current_app.logger.debug(
                    'Using email from profile as username')
                return email, email

            # Priority 2: preferred_username
            if 'preferred_username' in id_token_claims:
                username = id_token_claims['preferred_username']
                current_app.logger.debug(
                    'Using preferred_username from ID token')
                return username, email

            # Priority 3: sub (always present in OIDC)
            if 'sub' in id_token_claims:
                username = id_token_claims['sub']
                current_app.logger.debug(
                    'Using sub from ID token as last resort')
                return username, email

            # Should not reach here for valid OIDC provider
            current_app.logger.warning(
                'OIDC provider but no standard claims found in ID token')

        # For non-OIDC OAuth2 providers, email is required
        if email:
            current_app.logger.debug(
                'Using email as username for OAuth2 provider')
            return email, email

        return None, None

    def _extract_server_group_claims(self, profile_dict, id_token_claims):
        """
        Resolve allowed server groups from provider claim configuration.

        Config keys (per provider):
        - OAUTH2_SERVER_GROUP_CLAIM: claim name to read
        - OAUTH2_SERVER_GROUP_CLAIM_MAPPING: optional dict mapping
          claim-value -> server group name or list of names

        Claim values and group names are matched exactly (no trimming or
        case folding). Values that aren't strings (e.g. group objects
        emitted by some providers) are ignored.

        Returns:
            list[str] | None
            - list of allowed server group names if configured
            - None when claim-based server group filtering is not configured
        """
        provider = self.oauth2_config.get(self.oauth2_current_client) or {}
        claim_name = provider.get('OAUTH2_SERVER_GROUP_CLAIM')
        if not claim_name:
            return None

        claim_values = id_token_claims.get(claim_name)
        if claim_values is None:
            claim_values = profile_dict.get(claim_name)
        if claim_values is None:
            return []

        if not isinstance(claim_values, list):
            claim_values = [claim_values]

        mapping = provider.get('OAUTH2_SERVER_GROUP_CLAIM_MAPPING') or {}
        server_groups = []
        for value in claim_values:
            if not isinstance(value, str):
                current_app.logger.warning(
                    f'Ignoring non-string value in server group claim '
                    f'"{claim_name}".')
                continue

            mapped_groups = mapping.get(value)
            if mapped_groups is None:
                server_groups.append(value)
            elif isinstance(mapped_groups, str):
                server_groups.append(mapped_groups)
            elif isinstance(mapped_groups, list):
                server_groups.extend(
                    g for g in mapped_groups if isinstance(g, str))

        # Remove duplicates, preserving order
        return list(dict.fromkeys(server_groups))

    def _resolve_role_from_claims(self, profile_dict, id_token_claims):
        """
        Resolve the pgAdmin role of the user from provider claim
        configuration.

        Config keys (per provider):
        - OAUTH2_ROLE_CLAIM: claim name to read
        - OAUTH2_ROLE_CLAIM_MAPPING: dict mapping claim-value -> pgAdmin
          role name. The first entry whose value is in the claim wins, so
          more privileged roles should be listed first.

        Claim values are matched exactly. Values that aren't strings are
        ignored.

        Returns:
            str | None
            - the role name to assign; 'User' if no mapping entry matches
            - None when claim-based roles are not configured
        """
        provider = self.oauth2_config.get(self.oauth2_current_client) or {}
        claim_name = provider.get('OAUTH2_ROLE_CLAIM')
        if not claim_name:
            return None

        mapping = provider.get('OAUTH2_ROLE_CLAIM_MAPPING')
        if not isinstance(mapping, dict) or not mapping:
            current_app.logger.warning(
                'OAUTH2_ROLE_CLAIM is set but OAUTH2_ROLE_CLAIM_MAPPING is '
                'not a non-empty dictionary; user roles are not changed.')
            return None

        claim_values = id_token_claims.get(claim_name)
        if claim_values is None:
            claim_values = profile_dict.get(claim_name)
        if claim_values is None:
            claim_values = []
        if not isinstance(claim_values, list):
            claim_values = [claim_values]
        claim_values = {v for v in claim_values if isinstance(v, str)}

        for value, role_name in mapping.items():
            if value in claim_values:
                if not isinstance(role_name, str):
                    current_app.logger.warning(
                        f'OAUTH2_ROLE_CLAIM_MAPPING has a role that is not '
                        f'a string for "{value}"; user roles are not '
                        f'changed.')
                    return None
                return role_name
        return 'User'

    def _sync_user_role(self, user, role_name):
        """Give the user the given role, replacing any other role."""
        role = Role.query.filter_by(name=role_name).first()
        if role is None:
            current_app.logger.warning(
                f'Role "{role_name}" from OAUTH2_ROLE_CLAIM_MAPPING does not '
                f'exist; the role of user {user.username} is not changed.')
            return

        if [r.name for r in user.roles] == [role.name]:
            return

        user.roles = [role]
        db.session.commit()
        current_app.logger.info(
            f'OAUTH2 user {user.username} was given the role "{role.name}" '
            f'based on OAUTH2_ROLE_CLAIM.')

    def login(self, form):
        if not self.oauth2_current_client:
            error_msg = gettext('No OAuth2 provider available.')
            current_app.logger.error(error_msg)
            return False, error_msg

        # Don't let a previous login's server group claims outlive it; they
        # are set again below once this login has been authorised.
        session.pop('oauth2_server_group_claims', None)

        profile = self.get_user_profile()
        profile_dict = self.get_profile_dict(profile)

        profile_dict_keys = []
        if isinstance(profile_dict, dict):
            profile_dict_keys = sorted(profile_dict.keys())
        current_app.logger.debug(
            f'profile_dict keys: {profile_dict_keys}'
            if profile_dict_keys else 'profile_dict empty'
        )

        # Get ID token claims for OIDC providers
        id_token_claims = self._get_id_token_claims()
        id_token_claims_keys = []
        if isinstance(id_token_claims, dict):
            id_token_claims_keys = sorted(id_token_claims.keys())
        current_app.logger.debug(
            f'id_token_claims keys: {id_token_claims_keys}'
            if id_token_claims_keys else 'id_token_claims empty'
        )

        # For OIDC providers, we must have either ID token claims or profile
        if (
            self._is_oidc_provider() and
            not id_token_claims and
            not profile_dict
        ):
            error_msg = gettext("No profile data found from OIDC provider.")
            current_app.logger.error(error_msg)
            return False, error_msg

        # For non-OIDC providers, profile is required
        if not self._is_oidc_provider() and not profile_dict:
            error_msg = gettext("No profile data found.")
            current_app.logger.error(error_msg)
            return False, error_msg

        # Resolve username using OIDC-aware logic
        username, email = self._resolve_username(id_token_claims, profile_dict)

        if not username:
            if self._is_oidc_provider():
                error_msg = gettext(
                    'Could not extract username from OIDC claims. '
                    'Please ensure your OIDC provider returns standard '
                    'claims (email, preferred_username, or sub).'
                )
            else:
                error_msg = gettext(
                    'An email id or OAUTH2_USERNAME_CLAIM is required to '
                    'login into pgAdmin. Please update your OAuth2 profile '
                    'for email id or set OAUTH2_USERNAME_CLAIM config '
                    'parameter.'
                )
            current_app.logger.error(error_msg)
            return False, error_msg

        # config.py ships the key with a value of None, so test whether it
        # is set rather than whether it is present.
        additional_claims = self.oauth2_config.get(
            self.oauth2_current_client, {}).get('OAUTH2_ADDITIONAL_CLAIMS')

        # For OIDC providers, check ID token claims first, then userinfo
        # For non-OIDC providers, check userinfo only
        if self._is_oidc_provider():
            valid_idtoken, reason = self.__is_any_claim_valid(
                id_token_claims, additional_claims)
            current_app.logger.debug(
                f'ID token claim keys: {id_token_claims_keys}'
            )
            current_app.logger.debug(
                f'ID token validation reason: {reason}'
            )

            # If ID token validation succeeds, we're done
            if valid_idtoken:
                valid_combined = True
            else:
                # Fall back to userinfo profile
                valid_profile, reason = self.__is_any_claim_valid(
                    profile_dict, additional_claims)
                current_app.logger.debug(
                    f'Profile claim keys: {profile_dict_keys}'
                )
                current_app.logger.debug(
                    f'Profile validation reason: {reason}'
                )
                valid_combined = valid_profile
        else:
            # Non-OIDC: only check userinfo profile
            valid_combined, reason = self.__is_any_claim_valid(
                profile_dict, additional_claims)
            current_app.logger.debug(
                f'Profile claim keys: {profile_dict_keys}'
            )
            current_app.logger.debug(
                f'Validation reason: {reason}'
            )

        if not valid_combined:
            return_msg = (
                'The user is not authorized to login based on your identity '
                'profile. Please contact your administrator.'
            )

            additional_claim_names = []
            if isinstance(additional_claims, dict):
                additional_claim_names = sorted(additional_claims.keys())

            audit_msg = (
                f'The authenticated user {username} is not authorized to '
                'access pgAdmin based on OAUTH2 config. '
                'Reason: additional claims required. '
                f'additional_claim_names={additional_claim_names}, '
                f'profile_len={len(profile_dict)}, '
                f'profile_keys={profile_dict_keys}, '
                f'id_token_len={len(id_token_claims)}, '
                f'id_token_keys={id_token_claims_keys}.'
            )
            current_app.logger.warning(audit_msg)
            return False, return_msg

        # Server groups granted by the identity provider. This is read by
        # pgadmin.utils.server_access to decide which shared servers the
        # user can see; claims are only resolved at login.
        oauth2_server_group_claims = self._extract_server_group_claims(
            profile_dict, id_token_claims
        )
        if oauth2_server_group_claims is not None:
            session['oauth2_server_group_claims'] = \
                oauth2_server_group_claims

        role_name = self._resolve_role_from_claims(
            profile_dict, id_token_claims
        )

        user, msg = self.__auto_create_user(username, email)
        if user:
            user = db.session.query(User).filter_by(
                username=username, auth_source=OAUTH2).first()
            if role_name is not None:
                self._sync_user_role(user, role_name)
            current_app.login_manager.logout_view = \
                OAuth2Authentication.LOGOUT_VIEW
            current_app.logger.info(
                "OAUTH2 user {0} logged in.".format(username))
            return login_user(user), None
        return False, msg

    def get_user_profile(self):
        provider = self.oauth2_config.get(self.oauth2_current_client, {})
        client = self.oauth2_clients[self.oauth2_current_client]

        session['oauth2_token'] = self._authorize_access_token(
            self.oauth2_current_client, provider, client
        )

        session["oauth2_provider"] = self.oauth2_current_client

        # The key that encrypts this session's passwords when
        # MASTER_PASSWORD_REQUIRED is off. It must be random: the access
        # token is not, as crypto.pad() keeps only its first 32 characters,
        # and in a JWT those encode the header, which is the same for every
        # user of the identity provider and is not secret.
        session['pass_enc_key'] = secrets.token_urlsafe(32)

        # As above, the shipped config.py sets this to None, so only stash
        # it in the session when it actually holds a URL, and otherwise drop
        # any left over from an earlier login so that logout cannot redirect
        # to a different provider's URL.
        logout_url = self.oauth2_config.get(
            self.oauth2_current_client, {}).get('OAUTH2_LOGOUT_URL')
        if logout_url:
            session['oauth2_logout_url'] = logout_url
        else:
            session.pop('oauth2_logout_url', None)

        # For OIDC providers, parse the ID token JWT to extract claims.
        # We can skip the userinfo endpoint call if the ID token has
        # sufficient claims for authentication and authorization.
        if self._is_oidc_provider():
            id_token_claims = self._get_id_token_claims()
            # Check if we have basic required claims in ID token
            has_sufficient_claims = any([
                'email' in id_token_claims,
                'preferred_username' in id_token_claims,
                'sub' in id_token_claims
            ])

            # Default to requiring the userinfo endpoint unless we can prove
            # the ID token claims are sufficient for our configured needs.
            needs_userinfo = True

            if has_sufficient_claims:
                provider = self.oauth2_config.get(
                    self.oauth2_current_client, {}
                )
                username_claim = provider.get('OAUTH2_USERNAME_CLAIM')
                additional_claims = provider.get('OAUTH2_ADDITIONAL_CLAIMS')
                server_group_claim = provider.get('OAUTH2_SERVER_GROUP_CLAIM')
                role_claim = provider.get('OAUTH2_ROLE_CLAIM')

                # If custom username claim, additional authorization
                # claims, server-group or role claims are configured, they
                # may exist only in userinfo; don't skip userinfo unless ID
                # token has them.
                needs_userinfo = False
                if username_claim and username_claim not in id_token_claims:
                    needs_userinfo = True
                if isinstance(additional_claims, dict) and additional_claims:
                    missing_authz_keys = [
                        k for k in additional_claims.keys()
                        if k not in id_token_claims
                    ]
                    if missing_authz_keys:
                        needs_userinfo = True
                if (server_group_claim and
                        server_group_claim not in id_token_claims):
                    needs_userinfo = True
                if role_claim and role_claim not in id_token_claims:
                    needs_userinfo = True

            if has_sufficient_claims and not needs_userinfo:
                current_app.logger.debug(
                    'OIDC provider: using parsed ID token JWT claims, '
                    'skipping userinfo endpoint')
                # Return ID token claims as profile
                return id_token_claims
            else:
                current_app.logger.debug(
                    'OIDC provider: ID token JWT lacks standard claims, '
                    'falling back to userinfo endpoint')

        # For non-OIDC providers or when ID token is insufficient,
        # call the userinfo endpoint
        userinfo_endpoint = self.oauth2_config.get(
            self.oauth2_current_client, {}).get('OAUTH2_USERINFO_ENDPOINT')
        if not userinfo_endpoint:
            if self._is_oidc_provider():
                # OIDC provider should have provided claims in ID token
                current_app.logger.warning(
                    'OIDC provider has no userinfo endpoint configured '
                    'and ID token lacks standard claims')
            else:
                current_app.logger.error(
                    'OAUTH2_USERINFO_ENDPOINT not configured for '
                    'non-OIDC provider')
            return {}

        resp = self.oauth2_clients[self.oauth2_current_client].get(
            userinfo_endpoint,
            token=session['oauth2_token']
        )
        resp.raise_for_status()
        return resp.json()

    def authenticate(self, form):
        # Prefer the explicit oauth2 button value.
        # Avoid raising BadRequestKeyError when oauth2 isn't selected.
        # Keep the provider local: this instance is shared by every request,
        # and the callback reads the provider from the session instead.
        provider_name = request.form.get('oauth2_button')
        if not provider_name:
            return False, gettext('No OAuth2 provider selected.')
        redirect_url = url_for(OAUTH2_AUTHORIZE, _external=True)

        if provider_name not in self.oauth2_clients:
            return False, gettext(
                "Please set the configuration parameters properly.")
        return False, self.oauth2_clients[
            provider_name].authorize_redirect(redirect_url)

    def __auto_create_user(self, username, email):
        user = User.query.filter_by(username=username,
                                    auth_source=OAUTH2).first()
        if user:
            return True, {'username': username}
        else:
            if config.OAUTH2_AUTO_CREATE_USER:
                create_msg = ("Creating user {0} with email {1} "
                              "from auth source OAUTH2.")
                current_app.logger.info(create_msg.format(username,
                                                          email))
                return create_user({
                    'username': username,
                    'email': email,
                    'role': 2,
                    'active': True,
                    'auth_source': OAUTH2
                })
            else:
                return False, gettext('No Email/Username found.'
                                      ' Please contact your administrator.')

    def __is_any_claim_valid(self, identity, additional_claims):
        if additional_claims is None:
            reason = gettext("Additional claim config is None,"
                             " no check to do.")
            return (True, reason)
        if not isinstance(additional_claims, dict):
            reason = gettext("Additional claim check config is not a dict.")
            return (False, reason)
        if len(additional_claims.keys()) == 0:
            reason = gettext("Additional claim check config dict is empty.")
            return (False, reason)
        for key in additional_claims.keys():
            claim = identity.get(key)
            if claim is None:
                continue
            if not isinstance(claim, list):
                claim = [claim]
            authorized_claims = additional_claims.get(key)
            if not isinstance(authorized_claims, list):
                authorized_claims = [authorized_claims]
            if any(item in authorized_claims for item in claim):
                reason = gettext("Claim match found. Authorized access.")
                return True, reason
        reason = gettext("No match was found.")
        return False, reason
