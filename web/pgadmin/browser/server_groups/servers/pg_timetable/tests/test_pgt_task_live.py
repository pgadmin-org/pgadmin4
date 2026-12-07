##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import unittest
from unittest.mock import MagicMock

from pgadmin.browser.server_groups.servers.pg_timetable import (
    PGT_TASK_LIVE_SQL, get_pgt_task_live, has_pgt_task_live,
)
from pgadmin.browser.server_groups.servers.pg_timetable.tasks import _task_icon


class PgtTaskLiveTestCase(unittest.TestCase):
    def test_has_pgt_task_live_when_column_exists(self):
        conn = MagicMock()
        conn.execute_dict.return_value = (
            True, {'rows': [{'has_task_live': True}]}
        )

        status, result = has_pgt_task_live(conn)

        self.assertTrue(status)
        self.assertTrue(result)
        conn.execute_dict.assert_called_once_with(PGT_TASK_LIVE_SQL)

    def test_has_pgt_task_live_when_column_is_missing(self):
        conn = MagicMock()
        conn.execute_dict.return_value = (
            True, {'rows': [{'has_task_live': False}]}
        )

        status, result = has_pgt_task_live(conn)

        self.assertTrue(status)
        self.assertFalse(result)

    def test_has_pgt_task_live_when_query_fails(self):
        conn = MagicMock()
        conn.execute_dict.return_value = (False, 'boom')

        status, result = has_pgt_task_live(conn)

        self.assertFalse(status)
        self.assertEqual(result, 'boom')

    def test_get_pgt_task_live_caches_positive_result(self):
        manager = MagicMock()
        manager.db_info = {}
        conn = MagicMock()
        conn.execute_dict.return_value = (
            True, {'rows': [{'has_task_live': True}]}
        )

        self.assertEqual(get_pgt_task_live(manager, conn), (True, True))
        self.assertEqual(get_pgt_task_live(manager, conn), (True, True))
        conn.execute_dict.assert_called_once_with(PGT_TASK_LIVE_SQL)

    def test_get_pgt_task_live_rechecks_missing_column(self):
        manager = MagicMock()
        manager.db_info = {}
        conn = MagicMock()
        conn.execute_dict.side_effect = [
            (True, {'rows': [{'has_task_live': False}]}),
            (True, {'rows': [{'has_task_live': True}]}),
        ]

        self.assertEqual(get_pgt_task_live(manager, conn), (True, False))
        self.assertEqual(get_pgt_task_live(manager, conn), (True, True))
        self.assertEqual(conn.execute_dict.call_count, 2)

    def test_get_pgt_task_live_does_not_cache_errors(self):
        manager = MagicMock()
        manager.db_info = {}
        conn = MagicMock()
        conn.execute_dict.return_value = (False, 'boom')

        self.assertEqual(get_pgt_task_live(manager, conn), (False, 'boom'))
        self.assertNotIn(
            'has_task_live', manager.db_info.get('pgTimetable', {})
        )

    def test_task_icon_uses_disabled_icon_only_for_disabled_live_tasks(self):
        self.assertEqual(
            _task_icon({'live': False}, True), 'icon-pgt_chaintask-disabled'
        )
        self.assertEqual(
            _task_icon({'live': False}, False), 'icon-pgt_chaintask'
        )
        self.assertEqual(
            _task_icon({'live': True}, True), 'icon-pgt_chaintask'
        )
        self.assertEqual(_task_icon({}, True), 'icon-pgt_chaintask')
