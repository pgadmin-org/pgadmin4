##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Validation and rendering of the COPY options added in PostgreSQL 18
(LOG_VERBOSITY silent) and 19 (ON_ERROR set_null, HEADER <integer>).

The server version is mocked, so the 19_plus template is exercised without
a PostgreSQL 19 server."""

import json
import os
import re
from unittest.mock import patch, MagicMock

from pgadmin.utils.route import BaseTestGenerator
from regression import parent_node_dict


def _import_params(**kwargs):
    params = dict(
        filename='import.csv',
        format='csv',
        is_import=True,
        delimiter=',',
        quote='"',
        escape="'",
        database='postgres',
        schema='public',
        table='test_table',
        columns=[],
    )
    params.update(kwargs)
    return params


class IECopyOptionsUnitTest(BaseTestGenerator):
    """Test LOG_VERBOSITY silent, ON_ERROR set_null and HEADER <integer>."""

    import_export_url = '/import_export/job/{0}'

    scenarios = [
        ('PG 19 import with set_null, silent and header lines',
         dict(
             version=190000,
             params=_import_params(on_error='set_null',
                                   log_verbosity='silent',
                                   header=True, header_lines=3),
             expected_status=200,
             expected_cmd_opts=['FROM STDIN', 'HEADER 3',
                                'ON_ERROR set_null',
                                'LOG_VERBOSITY silent'],
         )),
        ('PG 19 import of text with set_null',
         dict(
             version=190000,
             params=_import_params(format='text', on_error='SET_NULL',
                                   log_verbosity='verbose'),
             expected_status=200,
             expected_cmd_opts=['FORMAT text', 'ON_ERROR set_null',
                                'LOG_VERBOSITY verbose'],
         )),
        ('PG 19 import with set_null leaves out REJECT_LIMIT',
         dict(
             version=190000,
             params=_import_params(on_error='set_null', reject_limit=5),
             expected_status=200,
             expected_cmd_opts=['ON_ERROR set_null'],
             not_expected_cmd_opts=['REJECT_LIMIT'],
         )),
        ('PG 19 import of binary leaves out set_null',
         dict(
             version=190000,
             params=_import_params(format='binary', on_error='set_null',
                                   log_verbosity='silent'),
             expected_status=200,
             expected_cmd_opts=['FORMAT binary'],
             not_expected_cmd_opts=['ON_ERROR', 'LOG_VERBOSITY'],
         )),
        ('PG 19 import with header and header lines given as a string',
         dict(
             version=190000,
             params=_import_params(header=True, header_lines='007'),
             expected_status=200,
             expected_cmd_opts=['HEADER 7'],
         )),
        ('PG 19 import with header and no header lines',
         dict(
             version=190000,
             params=_import_params(header=True, header_lines=''),
             expected_status=200,
             expected_cmd_opts=['HEADER'],
             not_expected_cmd_re=r'HEADER \d',
         )),
        ('PG 19 export leaves out header lines',
         dict(
             version=190000,
             params=_import_params(filename='export.csv', is_import=False,
                                   header=True, header_lines=3),
             expected_status=200,
             expected_cmd_opts=['TO STDOUT', 'HEADER'],
             not_expected_cmd_re=r'HEADER \d',
         )),
        ('PG 18 import with silent',
         dict(
             version=180000,
             params=_import_params(on_error='ignore',
                                   log_verbosity='silent'),
             expected_status=200,
             expected_cmd_opts=['ON_ERROR ignore', 'LOG_VERBOSITY silent'],
         )),
        ('PG 18 import leaves out header lines',
         dict(
             version=180000,
             params=_import_params(header=True, header_lines=3),
             expected_status=200,
             expected_cmd_opts=['HEADER'],
             not_expected_cmd_re=r'HEADER \d',
         )),
        ('PG 18 rejects set_null',
         dict(
             version=180000,
             params=_import_params(on_error='set_null'),
             expected_status=400,
             expected_err='On Error set_null requires PostgreSQL 19 or '
                          'later.',
         )),
        ('PG 18 export ignores a saved set_null',
         dict(
             version=180000,
             params=_import_params(filename='export.csv', is_import=False,
                                   on_error='set_null',
                                   log_verbosity='silent'),
             expected_status=200,
             expected_cmd_opts=['TO STDOUT'],
             not_expected_cmd_opts=['ON_ERROR', 'LOG_VERBOSITY'],
         )),
        ('PG 17 ignores a saved silent when On Error is stop',
         dict(
             version=170000,
             params=_import_params(on_error='stop',
                                   log_verbosity='silent'),
             expected_status=200,
             expected_cmd_opts=['FROM STDIN'],
             not_expected_cmd_opts=['ON_ERROR', 'LOG_VERBOSITY'],
         )),
        ('PG 16 ignores saved On Error and Log Verbosity values',
         dict(
             version=160000,
             params=_import_params(on_error='set_null',
                                   log_verbosity='silent'),
             expected_status=200,
             expected_cmd_opts=['FROM STDIN'],
             not_expected_cmd_opts=['ON_ERROR', 'LOG_VERBOSITY'],
         )),
        ('PG 17 rejects silent',
         dict(
             version=170000,
             params=_import_params(on_error='ignore',
                                   log_verbosity='silent'),
             expected_status=400,
             expected_err='Log Verbosity silent requires PostgreSQL 18 or '
                          'later.',
         )),
        ('Header lines of zero is rejected',
         dict(
             version=190000,
             params=_import_params(header=True, header_lines=0),
             expected_status=400,
             expected_err='Header lines must be a positive integer.',
         )),
        ('Negative header lines is rejected',
         dict(
             version=190000,
             params=_import_params(header=True, header_lines=-1),
             expected_status=400,
             expected_err='Header lines must be a positive integer.',
         )),
        ('Header lines with trailing SQL is rejected',
         dict(
             version=190000,
             params=_import_params(header=True,
                                   header_lines='1), PROGRAM (x'),
             expected_status=400,
             expected_err='Header lines must be a positive integer.',
         )),
        ('Boolean header lines is rejected',
         dict(
             version=190000,
             params=_import_params(header=True, header_lines=True),
             expected_status=400,
             expected_err='Header lines must be a positive integer.',
         )),
        ('Header lines above the int32 range is rejected',
         dict(
             version=190000,
             params=_import_params(header=True, header_lines=2147483648),
             expected_status=400,
             expected_err='Header lines must be a positive integer.',
         )),
    ]

    # The file names are made up, so the file an import reads is not
    # opened, and the commands expected are those built everywhere but
    # Windows.
    @patch('pgadmin.tools.import_export._open_stdin_file',
           side_effect=lambda path: os.open(os.devnull, os.O_RDONLY))
    @patch('pgadmin.tools.import_export.open_utility_file_or_error',
           side_effect=lambda path, for_write: (path, None, None))
    @patch('pgadmin.tools.import_export.IS_WIN', False)
    @patch('pgadmin.tools.import_export.BatchProcess')
    @patch('pgadmin.tools.import_export.does_utility_exist',
           return_value=None)
    @patch('pgadmin.tools.import_export.filename_with_file_manager_path')
    @patch('pgadmin.tools.import_export._save_import_export_settings')
    @patch('pgadmin.utils.driver.get_driver')
    def runTest(self, get_driver_mock, _save_mock, filename_mock,
                _util_mock, batch_process_mock, _open_mock, _stdin_mock):
        filename_mock.return_value = self.params['filename']

        conn_mock = MagicMock()
        conn_mock.connected.return_value = True
        manager_mock = MagicMock()
        manager_mock.version = self.version
        manager_mock.utility.return_value = '/usr/bin/psql'
        manager_mock.connection.return_value = conn_mock
        manager_mock.use_ssh_tunnel = False
        manager_mock.user = 'postgres'
        conn_mock.manager = manager_mock

        def qt_ident(_c, *args):
            return '.'.join(f'"{a}"' for a in args if a)

        def qt_literal(v, _c=None):
            return "'" + str(v).replace("'", "''") + "'"

        driver_mock = MagicMock()
        driver_mock.connection_manager.return_value = manager_mock
        driver_mock.qtIdent.side_effect = qt_ident
        get_driver_mock.return_value = driver_mock

        batch_inst = MagicMock()
        batch_inst.id = 1
        batch_inst.desc.message = 'job'
        batch_process_mock.return_value = batch_inst

        server_id = parent_node_dict["server"][-1]["server_id"]
        url = self.import_export_url.format(server_id)
        with patch.dict(self.app.jinja_env.filters, {
            'qtIdent': qt_ident,
            'qtLiteral': qt_literal,
        }):
            response = self.tester.post(url,
                                        data=json.dumps(self.params),
                                        content_type='html/json')

        self.assertEqual(response.status_code, self.expected_status)
        if self.expected_status != 200:
            self.assertEqual(json.loads(response.data)['errormsg'],
                             self.expected_err)
            self.assertFalse(batch_process_mock.called)
            return

        self.assertTrue(batch_process_mock.called)
        args = batch_process_mock.call_args_list[0][1]['args']
        cmd_str = args[args.index('--command') + 1]
        for opt in getattr(self, 'expected_cmd_opts', []):
            self.assertIn(opt, cmd_str)
        for opt in getattr(self, 'not_expected_cmd_opts', []):
            self.assertNotIn(opt, cmd_str)
        if hasattr(self, 'not_expected_cmd_re'):
            self.assertIsNone(re.search(self.not_expected_cmd_re, cmd_str))
