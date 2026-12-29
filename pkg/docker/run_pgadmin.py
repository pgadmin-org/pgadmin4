import builtins
import sys
builtins.SERVER_MODE = True

if hasattr(sys, 'set_lazy_imports'):
    # Python 3.15+: load these on first use rather than at startup. Most serve
    # features that a given install never uses (OAuth2, LDAP, Kerberos, cloud
    # deployment, the setup.py command line, ...).
    _LAZY = frozenset((
        'asyncio', 'authlib', 'babel', 'charset_normalizer', 'click',
        'cryptography', 'dateutil', 'dns', 'email_validator', 'engineio',
        'flask_security', 'gssapi', 'h11', 'html', 'http', 'jaraco',
        'joserfc', 'keyring', 'ldap3', 'more_itertools', 'oauthlib',
        'passlib', 'pdb', 'PIL', 'psutil', 'qrcode', 'requests', 'rich',
        'simple_websocket', 'socketio', 'sqlparse', 'tarfile', 'typer',
        'urllib3', 'werkzeug', 'wsproto'))
    sys.set_lazy_imports_filter(
        lambda importer, name, fromlist: name.partition('.')[0] in _LAZY)
    sys.set_lazy_imports('all')

from pgAdmin4 import app
