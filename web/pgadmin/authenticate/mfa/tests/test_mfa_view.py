##############################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##############################################################################
from unittest.mock import patch, MagicMock
from urllib.parse import quote, urlsplit
import config

from .utils import setup_mfa_app, MockCurrentUserId, MockUserMFA
from pgadmin.authenticate.mfa.views import _is_safe_redirect_url


__MFA_PACKAGE = '.'.join((__package__.split('.'))[:-1])
__AUTH_PACKAGE = '.'.join((__package__.split('.'))[:-2])


def check_validation_view_content(test):
    user_mfa_test_data = [
        MockUserMFA(1, "dummy", ""),
        MockUserMFA(1, "no-present-in-list", None),
    ]

    with patch(
        __MFA_PACKAGE + ".utils.current_user", return_value=MockCurrentUserId()
    ):
        with patch(__MFA_PACKAGE + ".utils.UserMFA") as mock_user_mfa:
            with test.app.test_request_context():
                mock_user_mfa.query.filter_by.return_value \
                    .all.return_value = user_mfa_test_data

                with patch(__AUTH_PACKAGE + ".session") as mock_session:
                    session = {
                        'auth_source_manager': {
                            'current_source': getattr(
                                test, 'auth_method', 'internal'
                            )
                        }
                    }

                    mock_session.__getitem__.side_effect = \
                        session.__getitem__

                    response = test.tester.get("/mfa/validate")

    test.assertEqual(response.status_code, 200)
    test.assertEqual(
        response.headers["Content-Type"], "text/html; charset=utf-8"
    )


# Targets a browser would send to another site, or to a non-http scheme.
_UNSAFE_NEXT_TARGETS = [
    "///evil.example",
    "///evil.example/browser/",
    "http:///evil.example",
    "http:////evil.example",
    "http:/evil.example",
    "HTTP:///evil.example",
    "https:///evil.example",
    "https:/evil.example",
    "//evil.example",
    "/\\evil.example",
    "/\t/evil.example",
    "/\n/evil.example",
    "/\r/evil.example",
    " //evil.example",
    "/\x00/evil.example",
    "/\x7f/evil.example",
    "https://evil.example",
    "javascript:alert(1)",
    "evil.example",
    "browser/",
]

# Targets that must still be honoured.
_SAFE_NEXT_TARGETS = [
    "/browser/",
    "/browser/?x=1#frag",
    "/pgadmin4/browser/?a=b&c=%2F%2Fd",
]


def check_safe_redirect_url_classification(test):
    """Unit-test the _is_safe_redirect_url helper across allowed and
    disallowed URL shapes. The helper is the single gate protecting the
    MFA flow from open-redirect abuse, so it deserves direct coverage
    independent of the view-level wiring.
    """
    with test.app.test_request_context(base_url="http://localhost/"):
        # Allowed: same-site relative paths, with query and fragment.
        for target in _SAFE_NEXT_TARGETS:
            test.assertTrue(_is_safe_redirect_url(target), repr(target))
        test.assertTrue(_is_safe_redirect_url("/mfa/register"))

        # Rejected: absolute URLs, even same-host ones. pgAdmin only ever
        # sends a relative path as 'next'.
        test.assertFalse(_is_safe_redirect_url("http://localhost/browser/"))

        # Rejected: external hosts in absolute and protocol-relative form.
        test.assertFalse(
            _is_safe_redirect_url("https://attacker.example/path")
        )
        test.assertFalse(_is_safe_redirect_url("//attacker.example/path"))
        test.assertFalse(_is_safe_redirect_url("http://attacker.example"))

        # Rejected: non-http schemes that browsers would still follow.
        test.assertFalse(_is_safe_redirect_url("javascript:alert(1)"))
        test.assertFalse(_is_safe_redirect_url("data:text/html,<script>"))

        # Rejected: backslash variants browsers normalize to forward
        # slashes, enabling protocol-relative bypasses.
        test.assertFalse(_is_safe_redirect_url("/\\attacker.example"))
        test.assertFalse(_is_safe_redirect_url("\\\\attacker.example"))

        # Rejected: empty / missing target.
        test.assertFalse(_is_safe_redirect_url(None))
        test.assertFalse(_is_safe_redirect_url(""))

        # Rejected: targets that Python's urljoin() reads as same-host
        # paths but browsers send off-site, and other browser parsing
        # quirks.
        for target in _UNSAFE_NEXT_TARGETS:
            test.assertFalse(_is_safe_redirect_url(target), repr(target))


def _setup_mfa_app_with_routes(test):
    """Bring up the dummy MFA app with SERVER_MODE on so that the
    ``mfa.validate`` blueprint gets registered. ``mfa_enabled`` short-
    circuits when SERVER_MODE is False, leaving the route unregistered
    and producing 404s instead of the redirect we want to assert on.
    """
    prior_server_mode = getattr(config, 'SERVER_MODE', False)
    config.SERVER_MODE = True
    try:
        setup_mfa_app(test)
    finally:
        config.SERVER_MODE = prior_server_mode


def check_validate_view_rejects_external_next(test):
    """When the MFA session is already authenticated, /mfa/validate
    short-circuits to a redirect to ``next``. An attacker-supplied
    external ``next`` must be replaced with the internal index URL --
    otherwise the endpoint is an open redirect inside the auth flow.
    """
    user_mfa_test_data = [
        MockUserMFA(1, "dummy", ""),
    ]

    fake_session = MagicMock()
    fake_session.get.return_value = True

    with patch(
        __MFA_PACKAGE + ".utils.current_user", return_value=MockCurrentUserId()
    ):
        with patch(__MFA_PACKAGE + ".utils.UserMFA") as mock_user_mfa:
            mock_user_mfa.query.filter_by.return_value \
                .all.return_value = user_mfa_test_data

            with patch(
                __MFA_PACKAGE + ".views.session", new=fake_session
            ):
                response = test.tester.get(
                    "/mfa/validate?next=https://attacker.example/path",
                    follow_redirects=False,
                )

    test.assertEqual(response.status_code, 302)
    location = response.headers.get("Location", "")
    test.assertNotIn("attacker.example", location)
    test.assertTrue(
        location.endswith("/browser") or location.endswith("/browser/"),
        "expected redirect to internal browser index, got: " + location,
    )


def _get_validate_with_mfa_session(test, next_url):
    """GET /mfa/validate?next=<next_url> with the MFA session already
    authenticated, so that the view redirects straight to ``next``.
    """
    fake_session = MagicMock()
    fake_session.get.return_value = True

    with patch(
        __MFA_PACKAGE + ".utils.current_user", return_value=MockCurrentUserId()
    ):
        with patch(__MFA_PACKAGE + ".utils.UserMFA") as mock_user_mfa:
            mock_user_mfa.query.filter_by.return_value \
                .all.return_value = [MockUserMFA(1, "dummy", "")]

            with patch(
                __MFA_PACKAGE + ".views.session", new=fake_session
            ):
                return test.tester.get(
                    "/mfa/validate?next=" + quote(next_url, safe=""),
                    follow_redirects=False,
                )


def _post_validate_with_unsafe_next(test, next_url):
    """POST /mfa/validate with mfa_method='dummy' and a 'next' field, with
    the MFA session not yet authenticated, so the view takes the POST
    branch (the same place a successful code/OTP submission redirects
    from) instead of the GET short-circuit covered elsewhere."""
    fake_session = MagicMock()
    fake_session.get.return_value = False

    with patch(
        __MFA_PACKAGE + ".utils.current_user", return_value=MockCurrentUserId()
    ):
        with patch(__MFA_PACKAGE + ".utils.UserMFA") as mock_user_mfa:
            mock_user_mfa.query.filter_by.return_value \
                .all.return_value = [MockUserMFA(1, "dummy", "")]

            with patch(
                __MFA_PACKAGE + ".views.session", new=fake_session
            ), patch(
                __MFA_PACKAGE + ".views.__handle_mfa_validation_request",
                return_value=None,
            ):
                return test.tester.post(
                    "/mfa/validate",
                    data={"next": next_url, "mfa_method": "dummy"},
                    follow_redirects=False,
                )


def check_validate_view_post_rejects_unsafe_next(test):
    """A successful POST to /mfa/validate (submitting the code/OTP) must
    not redirect to an unsafe 'next' either -- the GET path and the POST
    path validate it separately, so both need coverage."""
    for target in _UNSAFE_NEXT_TARGETS:
        response = _post_validate_with_unsafe_next(test, target)
        _assert_redirects_to_index(test, response, target)


def _assert_redirects_to_index(test, response, target):
    test.assertEqual(response.status_code, 302, repr(target))
    location = response.headers.get("Location", "")
    # Checking the parsed host (not just that the literal string
    # "evil.example" is absent from the Location header) catches a
    # redirect to a different host under any other name too.
    parsed = urlsplit(location)
    test.assertIn(
        parsed.netloc, ("", "localhost"),
        "expected a same-host redirect for " + repr(target) +
        ", got Location: " + location,
    )
    test.assertIn(
        location, ("/browser", "http://localhost/browser"),
        "expected redirect to internal browser index for " + repr(target) +
        ", got: " + location,
    )


def check_validate_view_rejects_browser_parsed_next(test):
    """/mfa/validate must not redirect to targets that urljoin() treats
    as same-host paths but which browsers send to another host, such as
    '///evil.example' and 'http:///evil.example'.
    """
    for target in _UNSAFE_NEXT_TARGETS:
        response = _get_validate_with_mfa_session(test, target)
        _assert_redirects_to_index(test, response, target)


def check_validate_view_honours_relative_next(test):
    """A legitimate relative 'next' must still be followed verbatim."""
    for target in _SAFE_NEXT_TARGETS:
        response = _get_validate_with_mfa_session(test, target)
        test.assertEqual(response.status_code, 302, repr(target))
        location = response.headers.get("Location", "")
        test.assertIn(
            location, (target, "http://localhost" + target),
            "expected redirect to " + repr(target) + ", got: " + location,
        )


def _mock_authenticated_user():
    user = MagicMock()
    user.is_authenticated = True
    user.id = 1
    return user


def check_register_view_post_rejects_unsafe_next(test):
    """Clicking 'Continue' on /mfa/register POSTs the hidden 'next' field
    back, and the view redirects to it; unsafe values must fall back to
    the browser index.
    """
    with patch(
        __MFA_PACKAGE + ".utils.current_user", return_value=MockCurrentUserId()
    ):
        with patch(__MFA_PACKAGE + ".utils.UserMFA") as mock_user_mfa:
            mock_user_mfa.query.filter_by.return_value \
                .all.return_value = [MockUserMFA(1, "dummy", "")]

            with patch(
                __MFA_PACKAGE + ".views.current_user",
                new=_mock_authenticated_user()
            ):
                for target in _UNSAFE_NEXT_TARGETS:
                    response = test.tester.post(
                        "/mfa/register",
                        data={"next": target, "continue": "Continue"},
                        follow_redirects=False,
                    )
                    _assert_redirects_to_index(test, response, target)


def check_register_view_get_drops_unsafe_next(test):
    """/mfa/register renders 'next' from the query string into a hidden
    form field; an unsafe value must never reach the page.
    """
    user = MagicMock()
    user.is_authenticated = False
    rendered = []

    def fake_render_template(template, **kwargs):
        rendered.append(kwargs.get("next_url"))
        return ""

    with patch(__MFA_PACKAGE + ".views.current_user", new=user), \
            patch(__MFA_PACKAGE + ".views.flash"), \
            patch(__MFA_PACKAGE + ".views._", side_effect=lambda s: s), \
            patch(__MFA_PACKAGE + ".views.render_template",
                  side_effect=fake_render_template):
        for target in _UNSAFE_NEXT_TARGETS:
            rendered.clear()
            response = test.tester.get(
                "/mfa/register?next=" + quote(target, safe=""),
            )
            test.assertEqual(response.status_code, 200, repr(target))
            test.assertEqual(rendered, [None], repr(target))

        for target in _SAFE_NEXT_TARGETS + ["internal"]:
            rendered.clear()
            test.tester.get("/mfa/register?next=" + quote(target, safe=""))
            test.assertEqual(rendered, [target], repr(target))


validation_view_scenarios = [
    (
        "Validation view of a MFA method should return a HTML tags",
        dict(start=setup_mfa_app, check=check_validation_view_content),
    ),
    (
        "_is_safe_redirect_url accepts internal targets and rejects "
        "external/non-http/backslash variants",
        dict(start=setup_mfa_app,
             check=check_safe_redirect_url_classification),
    ),
    (
        "/mfa/validate must not honor an external 'next' parameter "
        "(open-redirect regression)",
        dict(start=_setup_mfa_app_with_routes,
             check=check_validate_view_rejects_external_next),
    ),
    (
        "/mfa/validate must not honour a 'next' that browsers send "
        "off-site despite urljoin() reading it as same-host",
        dict(start=_setup_mfa_app_with_routes,
             check=check_validate_view_rejects_browser_parsed_next),
    ),
    (
        "/mfa/validate still honours a relative 'next'",
        dict(start=_setup_mfa_app_with_routes,
             check=check_validate_view_honours_relative_next),
    ),
    (
        "/mfa/validate POST must not redirect to an unsafe 'next'",
        dict(start=_setup_mfa_app_with_routes,
             check=check_validate_view_post_rejects_unsafe_next),
    ),
    (
        "/mfa/register POST must not redirect to an unsafe 'next'",
        dict(start=_setup_mfa_app_with_routes,
             check=check_register_view_post_rejects_unsafe_next),
    ),
    (
        "/mfa/register GET must not render an unsafe 'next'",
        dict(start=_setup_mfa_app_with_routes,
             check=check_register_view_get_drops_unsafe_next),
    ),
]
