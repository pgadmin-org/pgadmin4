##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Tests that get_storage_directory() only renames an old-style storage
directory (named after the part of the username before the '@') when no
other user could own it.

A user called 'jdoe' (LDAP, Kerberos, OAuth2 or webserver authentication)
keeps their files in STORAGE_DIR/jdoe, which is also the old-style name
for 'jdoe@example.com', so an unconditional rename would move jdoe's files
into the other user's directory.
"""

import os
import shutil
import tempfile
import unicodedata
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import config
from pgadmin.utils.paths import _normalize_dir_name, \
    _old_storage_dir_is_listed, get_storage_directory, \
    mark_old_storage_dir_deleted
from pgadmin.utils.route import BaseTestGenerator

# A sentinel 'others' value meaning "fail the query", rather than a list
# of other usernames, for the fail-closed scenario below.
QUERY_FAILS = object()


def storage_renames(mock_rename, root):
    """The calls to the patched os.rename() whose source is under root.

    os.rename is patched on the os module itself, so it catches every
    rename in the process, not only the one get_storage_directory() makes:
    on Windows the log file handler rotates pgadmin4.log with os.rename,
    which would make a plain assert_not_called() fail at random. Only a
    rename of a storage directory matters here. The drive is ignored, as
    a fake root may not name one.
    """
    def key(path):
        return os.path.normcase(
            os.path.normpath(os.path.splitdrive(str(path))[1]))

    root = key(root)
    return [c for c in mock_rename.call_args_list
            if c.args and key(c.args[0]).startswith(root + os.sep)]


class StorageDirMigrationTestCase(BaseTestGenerator):
    """The old-style directory is renamed only when nobody else maps to
    its name."""

    scenarios = [
        ('Directory of a user without an @ is not taken', dict(
            username='jdoe@example.com',
            others=['jdoe'],
            shared=False,
            renamed=False,
        )),
        ('Directory of a user differing only in case is not taken', dict(
            username='jdoe@example.com',
            others=['JDoe'],
            shared=False,
            renamed=False,
        )),
        ('Old-style name differing only in case is not taken', dict(
            username='jdoe@a.example',
            others=['JDoe@b.example'],
            shared=False,
            renamed=False,
        )),
        ('Directory shared by two old-style owners is not taken', dict(
            username='jdoe@a.example',
            others=['jdoe@b.example'],
            shared=False,
            renamed=False,
        )),
        ('Unambiguous old-style directory is migrated', dict(
            username='jdoe@example.com',
            others=['someone@example.com', 'jdoe2'],
            shared=False,
            renamed=True,
        )),
        ('A trailing dot differs only as Windows would fold it', dict(
            username='jdoe@example.com',
            others=['jdoe.'],
            shared=False,
            renamed=False,
        )),
        ('Unicode-normalization forms of a name are not distinct', dict(
            # The old-style name is 'joe' with a combining acute accent
            # on the 'e' (decomposed, NFD); 'others' below spells the
            # same name with the precomposed character (NFC) instead.
            username='jo' + 'é' + '@example.com',
            old_style_name='jo' + 'é',
            others=['joé'],
            shared=False,
            renamed=False,
        )),
        ('Long s plus a combining accent is not distinct from the '
         'precomposed letter', dict(
             # The attacker's old-style name spells an accented 's' as
             # the long s 'ſ' (U+017F) plus a combining acute accent
             # (U+0301) -- canonically equivalent to 's' with an acute,
             # but only once case is folded *before* recomposing: folding
             # case on the precomposed form first (the previous,
             # NFC-then-casefold order) leaves 'ſ' uncomposed with the
             # accent, so it never matches the victim's precomposed 'ś'.
             username='jo' + 'ſ' + '́' + '@evil.example',
             old_style_name='jo' + 'ſ' + '́',
             others=['jo' + 'ś' + '@victim.example'],
             shared=False,
             renamed=False,
         )),
        ('A failure to query the users refuses the rename', dict(
            username='jdoe@example.com',
            others=QUERY_FAILS,
            shared=False,
            renamed=False,
        )),
        ('Shared storage never renames a per-user directory', dict(
            username='jdoe@example.com',
            others=[],
            shared=True,
            renamed=False,
        )),
    ]

    # Overridden by the Unicode-normalization scenario, whose old-style
    # directory on disk is not literally named 'jdoe'.
    old_style_name = 'jdoe'

    def setUp(self):
        # Filesystem-only test: skip BaseTestGenerator's server setup.
        unittest.TestCase.setUp(self)
        self.outer = os.path.realpath(
            tempfile.mkdtemp(prefix='pga_storage_migrate_'))
        self.storage = os.path.join(self.outer, 'storage')
        self.old_dir = os.path.join(self.storage, self.old_style_name)
        os.makedirs(self.old_dir)
        with open(os.path.join(self.old_dir, '.pgpass'), 'w') as f:
            f.write('*:*:*:*:secret\n')
        self.shared_dir = os.path.join(self.storage, 'team')
        os.makedirs(self.shared_dir)
        # In shared storage the old-style name sits inside the shared
        # directory, so give it one there too.
        os.makedirs(os.path.join(self.shared_dir, 'jdoe'))

    def tearDown(self):
        shutil.rmtree(self.outer, ignore_errors=True)

    def runTest(self):
        user = SimpleNamespace(username=self.username)
        user_model = MagicMock()
        if self.others is QUERY_FAILS:
            user_model.query.all.side_effect = Exception('query failed')
        else:
            users = [SimpleNamespace(username=u)
                     for u in [self.username] + self.others]
            user_model.query.all.return_value = users
        shared_storage = [{'name': 'Team', 'path': self.shared_dir,
                           'restricted_access': False}]

        with patch.object(config, 'SERVER_MODE', True), \
                patch.object(config, 'STORAGE_DIR', self.storage), \
                patch.object(config, 'SHARED_STORAGE', shared_storage), \
                patch('pgadmin.utils.paths.User', user_model), \
                patch('pgadmin.utils.paths.os.rename',
                      wraps=os.rename) as mock_rename, \
                self.app.app_context():
            result = get_storage_directory(
                user=user, shared_storage='Team' if self.shared else '')

        if self.shared:
            self.assertEqual(result, self.shared_dir)
            self.assertTrue(
                os.path.isdir(os.path.join(self.shared_dir, 'jdoe')))
            self.assertTrue(os.path.isdir(self.old_dir))
            self.assertEqual(storage_renames(mock_rename, self.storage), [])
            return

        if self.others is QUERY_FAILS:
            self.assertEqual(storage_renames(mock_rename, self.storage), [])

        new_dir = os.path.join(
            self.storage, self.username.replace('@', '_'))
        self.assertEqual(result, new_dir)
        self.assertTrue(os.path.isdir(new_dir))
        moved = os.path.exists(os.path.join(new_dir, '.pgpass'))
        self.assertEqual(moved, self.renamed)
        # Positive control for storage_renames(): it does see the rename.
        self.assertEqual(
            len(storage_renames(mock_rename, self.storage)),
            1 if self.renamed else 0)
        self.assertEqual(os.path.isdir(self.old_dir), not self.renamed)


class NormalizeDirNameCanonicalCaselessTestCase(BaseTestGenerator):
    """_normalize_dir_name() must treat two spellings as equal whenever
    they are canonically equivalent once case is disregarded, regardless
    of which one precomposes its accented letters and which one doesn't
    -- the order of decomposing, folding case, and recomposing matters,
    not just performing all three steps."""

    scenarios = [
        ('Long s plus acute vs. precomposed s-acute',
         dict(a='jo' + 'ſ' + '́', b='jo' + 'ś')),
        ('Long s plus circumflex vs. precomposed s-circumflex',
         dict(a='jo' + 'ſ' + '̂', b='jo' + 'ŝ')),
        ('Long s plus dot-below vs. precomposed s-dot-below',
         dict(a='jo' + 'ſ' + '̣', b='jo' + 'ṣ')),
    ]

    def runTest(self):
        self.assertEqual(
            _normalize_dir_name(self.a), _normalize_dir_name(self.b))
        # Sanity check that the scenario actually exercises the bug: the
        # naive NFC-then-casefold order used before the fix must *not*
        # already consider these equal, otherwise the scenario proves
        # nothing.
        naive = unicodedata.normalize('NFC', self.a).casefold()
        naive_b = unicodedata.normalize('NFC', self.b).casefold()
        self.assertNotEqual(naive, naive_b)


class OldStorageDirMustBeListedTestCase(BaseTestGenerator):
    """get_storage_directory() must refuse to rename an old-style
    directory whose exact name is not actually present in its parent --
    even if os.path.exists() reports it as present, which is exactly
    what a filesystem's own case/Unicode/short-name folding can make
    happen for a name nothing was ever created with.

    This is deliberately independent of real filesystem folding (which
    is platform- and filesystem-specific, and the previous scenario
    already covers the Unicode case live): os.path.exists() is mocked to
    report the old-style directory as present, standing in for whatever
    folding behaviour produced that false positive, while the directory
    actually on disk (and so the only thing the parent's listing can
    report) is named differently. Only one user (no name collision for
    _old_storage_dir_is_claimed() to catch) is on the system, so this
    pins the listing check down on its own."""

    scenarios = [('The old-style path exists() only by filesystem '
                  'folding, not under its own name', dict())]

    def setUp(self):
        unittest.TestCase.setUp(self)
        self.outer = os.path.realpath(
            tempfile.mkdtemp(prefix='pga_storage_listdir_'))
        self.storage = os.path.join(self.outer, 'storage')
        os.makedirs(self.storage)
        # The directory actually on disk is 'JDoe', not 'jdoe'.
        self.real_dir = os.path.join(self.storage, 'JDoe')
        os.makedirs(self.real_dir)
        with open(os.path.join(self.real_dir, '.pgpass'), 'w') as f:
            f.write('*:*:*:*:secret\n')

    def tearDown(self):
        shutil.rmtree(self.outer, ignore_errors=True)

    def runTest(self):
        user = SimpleNamespace(username='jdoe@example.com')
        user_model = MagicMock()
        user_model.query.all.return_value = [user]
        old_dir = os.path.join(self.storage, 'jdoe')
        real_exists = os.path.exists

        def fake_exists(path):
            # Stand in for a filesystem that folds 'jdoe' onto 'JDoe',
            # the same way one that folds Unicode or an 8.3 short name
            # would make exists() report True for a name that isn't
            # actually in the directory listing.
            if path == old_dir:
                return True
            return real_exists(path)

        with patch.object(config, 'SERVER_MODE', True), \
                patch.object(config, 'STORAGE_DIR', self.storage), \
                patch('pgadmin.utils.paths.User', user_model), \
                patch('pgadmin.utils.paths.os.path.exists',
                      side_effect=fake_exists), \
                patch('pgadmin.utils.paths.os.rename') as mock_rename, \
                self.app.app_context():
            get_storage_directory(user=user, shared_storage='')

        self.assertEqual(storage_renames(mock_rename, self.storage), [])
        self.assertTrue(os.path.isdir(self.real_dir))
        self.assertTrue(
            os.path.exists(os.path.join(self.real_dir, '.pgpass')))


class OldStorageDirListingErrorFailsClosedTestCase(BaseTestGenerator):
    """_old_storage_dir_is_listed() must return False -- not True -- when
    it cannot list the parent directory at all, so a transient error
    (permission denied, the parent vanishing) refuses the rename instead
    of silently treating it as though the name had been found listed."""

    scenarios = [('scandir() raising refuses the rename', dict())]

    def setUp(self):
        unittest.TestCase.setUp(self)
        self.outer = os.path.realpath(
            tempfile.mkdtemp(prefix='pga_storage_listerr_'))
        self.storage = os.path.join(self.outer, 'storage')
        self.old_dir = os.path.join(self.storage, 'jdoe')
        os.makedirs(self.old_dir)
        with open(os.path.join(self.old_dir, '.pgpass'), 'w') as f:
            f.write('*:*:*:*:secret\n')

    def tearDown(self):
        shutil.rmtree(self.outer, ignore_errors=True)

    def test_is_listed_returns_false_on_scandir_error(self):
        with patch('pgadmin.utils.paths.os.scandir',
                   side_effect=OSError('denied')), \
                self.app.app_context():
            self.assertFalse(_old_storage_dir_is_listed(self.old_dir))

    def runTest(self):
        self.test_is_listed_returns_false_on_scandir_error()

        user = SimpleNamespace(username='jdoe@example.com')
        user_model = MagicMock()
        user_model.query.all.return_value = [user]

        with patch.object(config, 'SERVER_MODE', True), \
                patch.object(config, 'STORAGE_DIR', self.storage), \
                patch('pgadmin.utils.paths.User', user_model), \
                patch('pgadmin.utils.paths.os.scandir',
                      side_effect=OSError('denied')), \
                patch('pgadmin.utils.paths.os.rename') as mock_rename, \
                self.app.app_context():
            get_storage_directory(user=user, shared_storage='')

        self.assertEqual(storage_renames(mock_rename, self.storage), [])
        self.assertTrue(os.path.isdir(self.old_dir))
        self.assertTrue(
            os.path.exists(os.path.join(self.old_dir, '.pgpass')))


class DeletedOwnerMarkerRefusesMigrationTestCase(BaseTestGenerator):
    """Once mark_old_storage_dir_deleted() has marked an old-style
    directory as belonging to a deleted account, get_storage_directory()
    must refuse to migrate it into a new claimant's directory, even
    though no *current* user's username collides with it -- the only
    thing _old_storage_dir_is_claimed() on its own would catch."""

    scenarios = [('A new claimant does not inherit a deleted user\'s '
                  'old-style directory', dict())]

    def setUp(self):
        unittest.TestCase.setUp(self)
        self.outer = os.path.realpath(
            tempfile.mkdtemp(prefix='pga_storage_deleted_'))
        self.storage = os.path.join(self.outer, 'storage')
        self.old_dir = os.path.join(self.storage, 'jdoe')
        os.makedirs(self.old_dir)
        with open(os.path.join(self.old_dir, '.pgpass'), 'w') as f:
            f.write('*:*:*:*:secret\n')

    def tearDown(self):
        shutil.rmtree(self.outer, ignore_errors=True)

    def runTest(self):
        # The deleted account was 'jdoe' itself (an LDAP/webserver-style
        # username with no '@'); mark its directory as deleted the same
        # way delete_user() does.
        mark_old_storage_dir_deleted(self.storage, 'jdoe')
        self.assertTrue(os.path.exists(
            os.path.join(self.old_dir, '.pgadmin_deleted_owner')))

        # A new, unrelated account happens to normalize to the same
        # old-style name and is the only live user, so
        # _old_storage_dir_is_claimed() alone would allow the rename.
        user = SimpleNamespace(username='jdoe@newcorp.example')
        user_model = MagicMock()
        user_model.query.all.return_value = [user]

        with patch.object(config, 'SERVER_MODE', True), \
                patch.object(config, 'STORAGE_DIR', self.storage), \
                patch('pgadmin.utils.paths.User', user_model), \
                patch('pgadmin.utils.paths.os.rename') as mock_rename, \
                self.app.app_context():
            get_storage_directory(user=user, shared_storage='')

        self.assertEqual(storage_renames(mock_rename, self.storage), [])
        self.assertTrue(os.path.isdir(self.old_dir))
        self.assertTrue(
            os.path.exists(os.path.join(self.old_dir, '.pgpass')))


class SharedStorageNeverRenamesByItselfTestCase(BaseTestGenerator):
    """The 'not is_shared_storage' guard in get_storage_directory(), on
    its own, independent of anything the directory-exists checks happen
    to also catch.

    In a real shared-storage call the old-style name always sits one
    level inside the shared root (old_storage_dir ==
    os.path.join(storage_dir, name)), so the shared root can never be
    "not yet existing" while that old-style name under it already does;
    the 'not os.path.exists(storage_dir)' check alone would always be
    false there regardless of the is_shared_storage guard, which is
    exactly why StorageDirMigrationTestCase's own shared-storage scenario
    cannot, by directory layout alone, tell the two checks apart. Mocking
    os.path.exists lets this test ask about the guard by itself: with it
    in place, a rename is never attempted even when the other checks,
    taken alone, would allow one.
    """

    scenarios = [('The shared-storage guard blocks a rename even if the '
                  'other checks, alone, would allow one', dict())]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        storage_dir = '/fake/shared/root'
        old_storage_dir = os.path.join(storage_dir, 'jdoe')
        user = SimpleNamespace(username='jdoe@example.com')

        def fake_exists(path):
            # Old-style name exists, the "new" (here: the shared root
            # itself) does not -- a combination real directory nesting
            # cannot produce, asked for here on purpose.
            return path == old_storage_dir

        user_model = MagicMock()
        user_model.query.all.return_value = [user]
        shared_storage = [{'name': 'Team', 'path': storage_dir,
                           'restricted_access': False}]

        with patch.object(config, 'SERVER_MODE', True), \
                patch.object(config, 'SHARED_STORAGE', shared_storage), \
                patch('pgadmin.utils.paths.User', user_model), \
                patch('pgadmin.utils.paths.os.path.exists',
                      side_effect=fake_exists), \
                patch('pgadmin.utils.paths.os.makedirs'), \
                patch('pgadmin.utils.paths.os.rename') as mock_rename, \
                self.app.app_context():
            get_storage_directory(user=user, shared_storage='Team')

        self.assertEqual(storage_renames(mock_rename, storage_dir), [])
