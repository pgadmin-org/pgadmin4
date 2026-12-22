##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import json
from unittest.mock import patch

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils import server_utils
from pgadmin.tools.restore.new_database import ArchiveInspectionError
from pgadmin.tools.restore.tests import FAKE_FD, FAKE_PATH, patch_close

RAW_LIST = '; Archive created at 2026-01-01\n;     dbname: app_prod\n'


class ArchiveInfoTest(BaseTestGenerator):
    """Test the archive_info endpoint of the Restore tool"""

    scenarios = [
        ('An archive reports its format and database name', dict(
            inspect=('archive', 'app_prod'),
            resolved='/some/file', utility_error=False,
            expected_status=200, expected_success=1,
            expected_data={'format': 'archive', 'dbname': 'app_prod'})),
        ('A plain file reports its format and no database name', dict(
            inspect=('plain', None),
            resolved='/some/file', utility_error=False,
            expected_status=200, expected_success=1,
            expected_data={'format': 'plain', 'dbname': None})),
        ('An archive without a usable database name reports none', dict(
            inspect=('archive', None),
            resolved='/some/file', utility_error=False,
            expected_status=200, expected_success=1,
            expected_data={'format': 'archive', 'dbname': None})),
        ('An unreadable file reports the reason', dict(
            inspect=ArchiveInspectionError('bad header'),
            resolved='/some/file', utility_error=False,
            expected_status=200, expected_success=0,
            expected_text='bad header')),
        ('A missing utility is reported, not raised', dict(
            inspect=OSError('no such utility'),
            resolved='/some/file', utility_error=False,
            expected_status=200, expected_success=0,
            expected_text='could not be run')),
        ('An error never reveals the storage path', dict(
            inspect=ArchiveInspectionError(
                'could not open input file "/abs/storage/u/x.dump": '
                'No such file'),
            resolved='/abs/storage/u/x.dump', utility_error=False,
            expected_status=200, expected_success=0,
            expected_text='"rel/x.dump"',
            forbidden_text='/abs/storage')),
        ('An error naming the utility file hides it too', dict(
            inspect=ArchiveInspectionError('cannot read /tmp/opened.dump'),
            resolved='/abs/storage/u/x.dump', utility_error=False,
            opened='/tmp/opened.dump',
            expected_status=200, expected_success=0,
            expected_text='cannot read rel/x.dump',
            forbidden_text='/tmp/opened')),
        ('Empty pg_restore output still gives a message', dict(
            inspect=ArchiveInspectionError(''),
            resolved='/some/file', utility_error=False,
            expected_status=200, expected_success=0,
            expected_text='could not be read')),
        ('The descriptor is passed on and closed', dict(
            inspect=('archive', 'app_prod'),
            resolved='/some/file', utility_error=False,
            opened=FAKE_PATH, fd=FAKE_FD,
            expected_status=200, expected_success=1,
            expected_data={'format': 'archive', 'dbname': 'app_prod'})),
        ('The descriptor is closed when inspection fails', dict(
            inspect=ArchiveInspectionError('bad header'),
            resolved='/some/file', utility_error=False,
            opened=FAKE_PATH, fd=FAKE_FD,
            expected_status=200, expected_success=0,
            expected_text='bad header')),
        ('A missing file returns 410', dict(
            inspect=('archive', 'app_prod'),
            resolved=None, utility_error=False,
            expected_status=410, expected_success=0)),
        ('A missing pg_restore is reported', dict(
            inspect=('archive', 'app_prod'),
            resolved='/some/file', utility_error='pg_restore is gone',
            expected_status=200, expected_success=0,
            expected_text='pg_restore is gone')),
    ]

    @patch('pgadmin.tools.restore.open_utility_file_or_error')
    @patch('pgadmin.tools.restore.filename_with_file_manager_path')
    @patch('pgadmin.tools.restore.does_utility_exist')
    @patch('pgadmin.tools.restore.inspect_archive')
    @patch_close(FAKE_FD)
    def runTest(self, close_mock, inspect_mock, exists_mock, resolve_mock,
                open_mock):
        if isinstance(self.inspect, Exception):
            inspect_mock.side_effect = self.inspect
        else:
            inspect_mock.return_value = self.inspect
        exists_mock.return_value = self.utility_error
        resolve_mock.return_value = self.resolved
        fd = getattr(self, 'fd', None)
        open_mock.return_value = (
            getattr(self, 'opened', '/dev/fd/9'), fd, None)

        server_id = self.server_information['server_id']
        server_utils.connect_server(self, server_id)
        response = self.tester.post(
            '/restore/archive_info/{0}'.format(server_id),
            data=json.dumps({'file': 'rel/x.dump'}), content_type='html/json')

        self.assertEqual(response.status_code, self.expected_status)
        body = response.data.decode('utf-8')
        result = json.loads(body)
        self.assertEqual(result['success'], self.expected_success)
        if hasattr(self, 'expected_data'):
            self.assertEqual(result['data'], self.expected_data)
        if hasattr(self, 'expected_text'):
            self.assertIn(self.expected_text, result['errormsg'])
        self.assertNotIn('dbname: app_prod', body)
        if hasattr(self, 'forbidden_text'):
            self.assertNotIn(self.forbidden_text, body)
        if fd is not None:
            self.assertEqual(
                inspect_mock.call_args.kwargs['pass_fds'], (fd,))
            close_mock.assert_any_call(fd)
