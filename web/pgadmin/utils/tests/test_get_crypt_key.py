##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""get_crypt_key() must fail closed on a falsy stored key (issue #10140).

A crafted login POST with an empty ``password`` used to make
store_crypt_key() stash an empty key, and get_crypt_key() only treated
``None`` as missing -- so the empty key was returned and crypto.pad()
padded it to the constant key ``'}' * 32``. The fix treats any falsy key
as missing, so the random per-session ``pass_enc_key`` is used instead.

This drives get_crypt_key() directly (no server connection), which is the
check that distinguishes the fix: the empty-key scenarios return
``(True, '')`` on the old code and the session key (or ``(False, None)``)
on the fixed code.
"""

from unittest.mock import MagicMock, patch

import config
from pgadmin.utils import master_password
from pgadmin.utils.route import BaseTestGenerator


class GetCryptKeyFailClosedTestCase(BaseTestGenerator):
    """A falsy stored key must never be returned as the crypt key."""

    scenarios = [
        ('Empty stored key falls back to the random session key', dict(
            stored_key='', master_password_required=False,
            session_data={'pass_enc_key': 'random-session-key'},
            expected=(True, 'random-session-key'))),
        ('None stored key falls back to the random session key', dict(
            stored_key=None, master_password_required=False,
            session_data={'pass_enc_key': 'random-session-key'},
            expected=(True, 'random-session-key'))),
        ('Empty stored key with no session key is missing', dict(
            stored_key='', master_password_required=False,
            session_data={}, expected=(False, None))),
        ('Empty stored key with master password required is missing', dict(
            stored_key='', master_password_required=True,
            session_data={'pass_enc_key': 'random-session-key'},
            expected=(False, None))),
        ('A real stored key is returned unchanged', dict(
            stored_key='a-real-key', master_password_required=False,
            session_data={}, expected=(True, 'a-real-key'))),
    ]

    def setUp(self):
        self._saved = (config.SERVER_MODE, config.MASTER_PASSWORD_REQUIRED)
        config.SERVER_MODE = True

    def runTest(self):
        config.MASTER_PASSWORD_REQUIRED = self.master_password_required

        key_manager = MagicMock()
        key_manager.get.return_value = self.stored_key
        fake_app = MagicMock()
        fake_app.keyManager = key_manager

        with patch.object(master_password, 'current_app', fake_app), \
                patch.object(master_password, 'session', self.session_data):
            result = master_password.get_crypt_key()

        self.assertEqual(result, self.expected)

    def tearDown(self):
        config.SERVER_MODE, config.MASTER_PASSWORD_REQUIRED = self._saved
