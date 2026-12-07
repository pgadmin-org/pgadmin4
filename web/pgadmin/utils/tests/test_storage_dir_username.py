##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests that a username can never give a user a storage directory outside
the storage root.

Usernames from LDAP, OAuth2, Kerberos and webserver authentication are not
validated by pgAdmin, so a user called '..' was given the parent of the
storage root (usually DATA_DIR, holding the configuration database and the
session files) as their storage directory, and a user called '.' was given
the storage root itself, holding every other user's files.
"""

import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from werkzeug.exceptions import InternalServerError

import config
from pgadmin.utils.paths import (
    _check_user_storage_dir, create_users_storage_directory,
    get_storage_directory, preprocess_username)
from pgadmin.utils.route import BaseTestGenerator


class _StorageRootMixin:
    """Builds a DATA_DIR-like directory holding a storage root."""

    def setUp(self):
        # Filesystem-only tests: skip BaseTestGenerator's server setup.
        unittest.TestCase.setUp(self)
        self.outer = os.path.realpath(
            tempfile.mkdtemp(prefix='pga_storage_username_'))
        self.storage = os.path.join(self.outer, 'storage')
        os.makedirs(os.path.join(self.storage, 'jdoe'))

    def tearDown(self):
        shutil.rmtree(self.outer, ignore_errors=True)

    def _patches(self, users=()):
        user_model = MagicMock()
        user_model.query.all.return_value = [
            SimpleNamespace(username=u) for u in users]
        return (patch.object(config, 'SERVER_MODE', True),
                patch.object(config, 'STORAGE_DIR', self.storage),
                patch('pgadmin.utils.paths.User', user_model))


class StorageDirUsernameTestCase(_StorageRootMixin, BaseTestGenerator):
    """Every username gets a directory directly beneath the storage
    root."""

    scenarios = [
        ('Username .. stays beneath the storage root', dict(
            username='..', expected='pga_user_dotdot')),
        ('Username . stays beneath the storage root', dict(
            username='.', expected='pga_user_dot')),
        ('Username ..@example.com stays beneath the storage root', dict(
            username='..@example.com', expected='.._example.com')),
        ('Username .@example.com stays beneath the storage root', dict(
            username='.@example.com', expected='._example.com')),
        ('Username ../.. stays beneath the storage root', dict(
            username='../..', expected='..slash..')),
        ('An ordinary username is unchanged', dict(
            username='jdoe', expected='jdoe')),
    ]

    def runTest(self):
        user = SimpleNamespace(username=self.username)
        p1, p2, p3 = self._patches([self.username, 'jdoe'])
        with p1, p2, p3, self.app.app_context():
            result = get_storage_directory(user=user)

        self.assertEqual(result, os.path.join(self.storage, self.expected))
        self.assertTrue(os.path.isdir(result))
        # The other user's directory is untouched, and nothing above the
        # storage root was renamed or created.
        self.assertTrue(os.path.isdir(os.path.join(self.storage, 'jdoe')))
        self.assertEqual(sorted(os.listdir(self.outer)), ['storage'])


class CreateUsersStorageDirTestCase(_StorageRootMixin, BaseTestGenerator):
    """Creating every user's directory at startup stays beneath the
    storage root too."""

    scenarios = [
        ('Startup creates dot usernames beneath the storage root', dict()),
    ]

    def runTest(self):
        p1, p2, p3 = self._patches(['..', '.', 'jdoe'])
        with p1, p2, p3, self.app.app_context():
            create_users_storage_directory()

        self.assertEqual(sorted(os.listdir(self.storage)),
                         ['jdoe', 'pga_user_dot', 'pga_user_dotdot'])
        self.assertEqual(sorted(os.listdir(self.outer)), ['storage'])


class DistinctUsersDistinctDirsTestCase(BaseTestGenerator):
    """Names the function maps specially must not collapse onto one
    directory on a filesystem that drops trailing dots and spaces, as
    Windows does, and none may become the storage root there ('...')."""

    scenarios = [('Usernames mapped specially stay distinct', dict())]

    def runTest(self):
        usernames = ['.', '..', '', 'jdoe', '...', ' ', '. .']
        mapped = [preprocess_username(u) for u in usernames]
        # What Windows would call each directory.
        on_windows = [m.rstrip('. ') for m in mapped]
        self.assertNotIn('', on_windows, mapped)
        self.assertEqual(len(set(on_windows)), len(usernames), mapped)
        for m in mapped:
            self.assertNotIn(m, ('.', '..'))


class CheckUserStorageDirTestCase(_StorageRootMixin, BaseTestGenerator):
    """The containment check refuses anything but a direct child of the
    storage root."""

    scenarios = [
        ('Parent of the storage root is refused', dict(
            child='..', allowed=False)),
        ('The storage root itself is refused', dict(
            child='.', allowed=False)),
        ('A nested directory is refused', dict(
            child=os.path.join('jdoe', 'sub'), allowed=False)),
        ('An absolute path elsewhere is refused', dict(
            child=os.path.abspath(os.sep), allowed=False)),
        ('A direct child is accepted', dict(
            child='jdoe', allowed=True)),
    ]

    def runTest(self):
        path = os.path.join(self.storage, self.child)
        if self.allowed:
            _check_user_storage_dir(self.storage, path)
        else:
            with self.assertRaises(InternalServerError):
                _check_user_storage_dir(self.storage, path)
