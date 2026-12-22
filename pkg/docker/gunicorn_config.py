import importlib.util
import os

import gunicorn

# Can be resolved because of how Dockerfile organizes the code during build
from config import JSON_LOGGER, CONSOLE_LOG_LEVEL, CONSOLE_LOG_FORMAT_JSON

gunicorn.SERVER_SOFTWARE = "Python"


def _load_tls_helpers():
    # pgadmin/utils/tls.py needs only the standard library and config, but
    # importing it as pgadmin.utils.tls would run pgadmin/__init__.py and
    # load Flask, so load it by path instead. The Dockerfile copies this
    # file and the pgadmin package into the same directory.
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'pgadmin', 'utils', 'tls.py')
    spec = importlib.util.spec_from_file_location('pgadmin_tls', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_tls = _load_tls_helpers()


def ssl_context(conf, default_ssl_context_factory):
    """Gunicorn hook: apply TLS_MIN_VERSION and TLS_GROUPS to the HTTPS
    listener's context."""
    return _tls.apply_tls_settings(default_ssl_context_factory())


# Include the authenticated user identity in the access log.
# %({x-remote-user}o)s reads the X-Remote-User response header set by pgAdmin
# for authenticated requests; unauthenticated requests log '-'.
access_log_format = (
    '%(h)s %(l)s %({x-remote-user}o)s %(t)s "%(r)s" %(s)s %(b)s '
    '"%(f)s" "%(a)s"'
)

if JSON_LOGGER:
    logconfig_dict = {
        "version": 1,
        "disable_existing_loggers": False,
        "root": {"level": CONSOLE_LOG_LEVEL, "handlers": []},
        "loggers": {
            "gunicorn.error": {
                "level": CONSOLE_LOG_LEVEL,
                "handlers": ["error_console"],
                "propagate": True,
                "qualname": "gunicorn.error",
            },
            "gunicorn.access": {
                "level": CONSOLE_LOG_LEVEL,
                "handlers": ["console"],
                "propagate": True,
                "qualname": "gunicorn.access",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "json",
                "stream": "ext://sys.stdout",
            },
            "error_console": {
                "class": "logging.StreamHandler",
                "formatter": "json",
                "stream": "ext://sys.stderr",
            },
        },
        "formatters": {
            "json": {
                "class": "jsonformatter.JsonFormatter",
                "format": CONSOLE_LOG_FORMAT_JSON,
            },
        },
    }
