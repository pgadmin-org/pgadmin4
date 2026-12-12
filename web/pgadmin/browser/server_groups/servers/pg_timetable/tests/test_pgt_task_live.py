##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

from unittest.mock import MagicMock

from pgadmin.utils.route import BaseTestGenerator

from pgadmin.browser.server_groups.servers.pg_timetable import (
    PGT_TASK_LIVE_SQL, get_pgt_task_live, has_pgt_task_live,
)
from pgadmin.browser.server_groups.servers.pg_timetable.tasks import _task_icon


class PgtTaskLiveTestCase(BaseTestGenerator):
    """Unit checks for the timetable.task.live capability helpers."""

    scenarios = [
        ('Column exists', dict(case='_check_column_exists')),
        ('Column is missing', dict(case='_check_column_missing')),
        ('Query fails', dict(case='_check_query_failure')),
        ('Positive result is cached', dict(case='_check_positive_cached')),
        ('Missing column is rechecked',
         dict(case='_check_missing_rechecked')),
        ('Errors are not cached', dict(case='_check_errors_not_cached')),
        ('Disabled icon needs the capability and a disabled task',
         dict(case='_check_disabled_icon')),
    ]

    def runTest(self):
        getattr(self, self.case)()

    def _check_column_exists(self):
        conn = MagicMock()
        conn.execute_dict.return_value = (
            True, {'rows': [{'has_task_live': True}]}
        )

        status, result = has_pgt_task_live(conn)

        self.assertTrue(status)
        self.assertTrue(result)
        conn.execute_dict.assert_called_once_with(PGT_TASK_LIVE_SQL)

    def _check_column_missing(self):
        conn = MagicMock()
        conn.execute_dict.return_value = (
            True, {'rows': [{'has_task_live': False}]}
        )

        status, result = has_pgt_task_live(conn)

        self.assertTrue(status)
        self.assertFalse(result)

    def _check_query_failure(self):
        conn = MagicMock()
        conn.execute_dict.return_value = (False, 'boom')

        status, result = has_pgt_task_live(conn)

        self.assertFalse(status)
        self.assertEqual(result, 'boom')

    def _check_positive_cached(self):
        manager = MagicMock()
        manager.db_info = {}
        conn = MagicMock()
        conn.execute_dict.return_value = (
            True, {'rows': [{'has_task_live': True}]}
        )

        self.assertEqual(get_pgt_task_live(manager, conn), (True, True))
        self.assertEqual(get_pgt_task_live(manager, conn), (True, True))
        conn.execute_dict.assert_called_once_with(PGT_TASK_LIVE_SQL)

    def _check_missing_rechecked(self):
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

    def _check_errors_not_cached(self):
        manager = MagicMock()
        manager.db_info = {}
        conn = MagicMock()
        conn.execute_dict.return_value = (False, 'boom')

        self.assertEqual(get_pgt_task_live(manager, conn), (False, 'boom'))
        self.assertNotIn(
            'has_task_live', manager.db_info.get('pgTimetable', {})
        )

    def _check_disabled_icon(self):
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
