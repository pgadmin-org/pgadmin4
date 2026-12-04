##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import inspect
import json
from unittest.mock import MagicMock, patch

import config
from pgadmin.utils.route import BaseTestGenerator
import pgadmin.tools.sqleditor as sqleditor


class _FakeSession(dict):
    """A Flask session stand-in with a session id."""
    sid = 'session-limit'


class TestAutocompleteLengthLimit(BaseTestGenerator):
    """
    Autocomplete parses the whole query text, so text longer than
    AUTOCOMPLETE_MAX_QUERY_LENGTH must get no suggestions and must not be
    parsed at all.
    """
    LIMIT = 100
    SHORT = 'SELECT * FROM '
    LONG = 'SELECT * FROM ' + 'x' * LIMIT

    scenarios = [
        ('Text within the limit is parsed',
         dict(limit=LIMIT, full=SHORT, before=SHORT, parsed=True)),
        ('Long full text is not parsed',
         dict(limit=LIMIT, full=LONG, before=SHORT, parsed=False)),
        ('Long text before the cursor is not parsed',
         dict(limit=LIMIT, full=SHORT, before=LONG, parsed=False)),
        ('A limit of 0 disables the check',
         dict(limit=0, full=LONG, before=LONG, parsed=True)),
        ('A limit of None disables the check',
         dict(limit=None, full=LONG, before=LONG, parsed=True)),
    ]

    TRANS_ID = 4243

    def setUp(self):
        self.saved_objects = dict(sqleditor.auto_complete_objects)
        sqleditor.auto_complete_objects.clear()

    def tearDown(self):
        sqleditor.auto_complete_objects.clear()
        sqleditor.auto_complete_objects.update(self.saved_objects)

    def runTest(self):
        conn = MagicMock(name='conn')
        ac_obj = MagicMock()
        ac_obj.conn = conn
        ac_obj.get_completions.return_value = {'t': {'object_type': 'table'}}
        trans_obj = MagicMock(sid=1, did=2)

        with self.app.test_request_context(
                data=json.dumps([self.full, self.before])), \
            patch.object(config, 'AUTOCOMPLETE_MAX_QUERY_LENGTH',
                         self.limit), \
            patch.object(sqleditor, 'session', _FakeSession()), \
            patch.object(sqleditor, 'check_and_upgrade_to_qt',
                         return_value=(False, None)), \
            patch.object(sqleditor, 'check_transaction_status',
                         return_value=(True, None, conn, trans_obj, {})), \
            patch.object(sqleditor, 'SQLAutoComplete',
                         return_value=ac_obj):
            # inspect.unwrap() reaches the raw view through however many
            # decorators (permissions_required, pga_login_required, ...)
            # currently wrap it, rather than hardcoding that count here.
            response = inspect.unwrap(sqleditor.auto_complete)(
                self.TRANS_ID)

        data = json.loads(response.data.decode('utf-8'))['data']
        self.assertTrue(data['status'])
        if self.parsed:
            ac_obj.get_completions.assert_called_once_with(
                self.full, self.before)
            self.assertEqual(data['result'],
                             {'t': {'object_type': 'table'}})
        else:
            ac_obj.get_completions.assert_not_called()
            self.assertEqual(data['result'], {})
