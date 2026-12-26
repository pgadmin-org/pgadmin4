##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests for /misc/upgrade_check deciding whether to offer an in-app update.

The desktop runtime passes auto_update_disabled=true on Intel Macs, which
releases after 9.21 are not built for, and on Windows if pgAdmin was not
installed by its installer; the server must then send the plain 'new version
available' response with the download link, whilst Apple Silicon Macs and
other Windows installations get the auto-update response.
"""

import io
import json
from unittest.mock import patch

import pgadmin.misc as misc_module
from pgadmin.utils.route import BaseTestGenerator

CURRENT_VERSION_INT = 92100
NEWER_VERSION_INT = 92200
DOWNLOAD_URL = 'https://example.com/download/'
AUTO_UPDATE_URLS = {
    'macos': 'https://example.com/macos',
    'windows': 'https://example.com/windows',
}


class _FakeResponse(io.BytesIO):
    def getcode(self):
        return 200


class TestUpgradeCheckAutoUpdate(BaseTestGenerator):
    scenarios = [
        ('Intel macOS, newer release: plain notice with download link',
         dict(sys_platform='darwin', disabled=True,
              upgrade_version_int=NEWER_VERSION_INT,
              expected={'outdated': True, 'check_for_auto_updates': False,
                        'download_url': DOWNLOAD_URL})),
        ('Intel macOS, up to date: no auto-update offered',
         dict(sys_platform='darwin', disabled=True,
              upgrade_version_int=CURRENT_VERSION_INT,
              expected={'outdated': False},
              absent=['check_for_auto_updates', 'auto_update_url'])),
        ('Apple Silicon macOS, newer release: auto-update offered',
         dict(sys_platform='darwin', disabled=False,
              upgrade_version_int=NEWER_VERSION_INT,
              expected={'outdated': True, 'check_for_auto_updates': True,
                        'platform': 'macos',
                        'auto_update_url': AUTO_UPDATE_URLS['macos']})),
        ('Apple Silicon macOS, up to date: auto-update stays enabled',
         dict(sys_platform='darwin', disabled=False,
              upgrade_version_int=CURRENT_VERSION_INT,
              expected={'outdated': False, 'check_for_auto_updates': True,
                        'auto_update_url': AUTO_UPDATE_URLS['macos']})),
        ('Windows, newer release: auto-update offered, with the download '
         'link to fall back to',
         dict(sys_platform='win32', disabled=False,
              upgrade_version_int=NEWER_VERSION_INT,
              expected={'outdated': True, 'check_for_auto_updates': True,
                        'platform': 'windows',
                        'auto_update_url': AUTO_UPDATE_URLS['windows'],
                        'download_url': DOWNLOAD_URL})),
        ('Windows, not installed by the installer: plain notice with '
         'download link',
         dict(sys_platform='win32', disabled=True,
              upgrade_version_int=NEWER_VERSION_INT,
              expected={'outdated': True, 'check_for_auto_updates': False,
                        'download_url': DOWNLOAD_URL})),
    ]

    def runTest(self):
        versions = {
            misc_module.config.UPGRADE_CHECK_KEY: {
                'version': '9.22',
                'version_int': self.upgrade_version_int,
                'download_url': DOWNLOAD_URL,
                'auto_update_url': AUTO_UPDATE_URLS,
            }
        }
        url = '/misc/upgrade_check?trigger_update_check=false'
        if self.disabled:
            url += '&auto_update_disabled=true'

        with patch.object(misc_module.config, 'SERVER_MODE', False), \
                patch.object(misc_module.config, 'UPGRADE_CHECK_ENABLED',
                             True), \
                patch.object(misc_module.config, 'APP_VERSION_INT',
                             CURRENT_VERSION_INT), \
                patch.object(misc_module.sys, 'platform',
                             self.sys_platform), \
                patch('pgadmin.misc.get_setting', return_value='0'), \
                patch('pgadmin.misc.store_setting'), \
                patch('pgadmin.misc.urlopen',
                      return_value=_FakeResponse(
                          json.dumps(versions).encode('utf-8'))):
            response = self.tester.get(url)

        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data.decode('utf-8'))['data']
        for key, value in self.expected.items():
            self.assertEqual(data.get(key), value, key)
        for key in getattr(self, 'absent', []):
            self.assertNotIn(key, data)
