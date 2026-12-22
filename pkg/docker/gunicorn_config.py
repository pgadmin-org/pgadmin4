import functools
import importlib.util
import json
import os
import subprocess
import sys

import gunicorn

gunicorn.SERVER_SOFTWARE = "Python"

_APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _read_config(*names):
    """
    Return the values of the given pgAdmin settings.

    Importing config also imports the pgadmin package, and with it Flask,
    SQLAlchemy and so on. The Gunicorn master, which runs this file, never
    needs them but would hold that memory for as long as it runs, so read
    the settings in a short-lived process instead.
    """
    code = ('import json, sys, config; print("\\n" + json.dumps('
            '[getattr(config, n) for n in sys.argv[1:]]))')
    env = dict(os.environ,
               PYTHONPATH=os.pathsep.join([_APP_DIR, *sys.path]))
    out = subprocess.run([sys.executable, '-c', code, *names], cwd=_APP_DIR,
                         env=env, stdout=subprocess.PIPE, text=True).stdout
    # Judge by the output, not the exit status: when Gunicorn reloads this
    # file, its own SIGCHLD handler may collect the status first.
    try:
        return json.loads(out.splitlines()[-1])
    except (IndexError, ValueError):
        raise RuntimeError("Could not read pgAdmin's configuration. Any "
                           "error in it is shown above.") from None


JSON_LOGGER, CONSOLE_LOG_LEVEL, CONSOLE_LOG_FORMAT_JSON = _read_config(
    'JSON_LOGGER', 'CONSOLE_LOG_LEVEL', 'CONSOLE_LOG_FORMAT_JSON')


@functools.lru_cache(maxsize=None)
def _load_tls_helpers():
    """
    Load pgadmin/utils/tls.py by path.

    It needs only the standard library and config, but importing it as
    pgadmin.utils.tls would run pgadmin/__init__.py and load Flask. The
    Dockerfile copies this file and the pgadmin package into the same
    directory. It is loaded on first use, which is in the worker, as it
    imports config.
    """
    path = os.path.join(_APP_DIR, 'pgadmin', 'utils', 'tls.py')
    spec = importlib.util.spec_from_file_location('pgadmin_tls', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ssl_context(conf, default_ssl_context_factory):
    """Gunicorn hook: apply TLS_MIN_VERSION and TLS_GROUPS to the HTTPS
    listener's context."""
    return _load_tls_helpers().apply_tls_settings(
        default_ssl_context_factory())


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
