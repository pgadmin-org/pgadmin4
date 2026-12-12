##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Tests for merging session changes made by separate processes that share a
session directory, and for keeping single-process behaviour unchanged.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask

import config
from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils import session as session_module
from pgadmin.utils.session import CachingSessionManager, \
    FileBackedSessionManager, ManagedSession, _merge_session_data


SECRET = "test-secret-key-do-not-use-in-prod"
SID = "5e550000-0000-4000-8000-000000000001"


class _NoEquality:
    """A value whose only equality is identity."""

    def __eq__(self, other):
        return self is other

    __hash__ = object.__hash__


_OPAQUE = _NoEquality()


class _SessionDirMixin:
    """A private session directory; no database is needed."""

    def setUp(self):
        unittest.TestCase.setUp(self)
        self.tmpdir = tempfile.mkdtemp(prefix="pga_session_mp_test_")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def manager(self):
        return FileBackedSessionManager(
            path=self.tmpdir, secret=SECRET, disk_write_delay=0)

    def stored_session(self, data):
        """Write a signed session holding `data` and return it."""
        sess = ManagedSession(data, sid=SID)
        sess.sign(SECRET)
        self.manager().put(sess)
        return sess


class TestMergeSessionData(BaseTestGenerator):
    """Merging keeps every change that does not touch the same key or
    mapping entry, and this process's change where both do."""

    scenarios = [
        ('another process adds a key', dict(
            base={'a': 1}, ours={'a': 1}, theirs={'a': 1, 'b': 2},
            expected={'a': 1, 'b': 2})),
        ('each process adds a different key', dict(
            base={}, ours={'a': 1}, theirs={'b': 2},
            expected={'a': 1, 'b': 2})),
        ('another process removes a key this one left alone', dict(
            base={'a': 1, 'b': 2}, ours={'a': 1, 'b': 2}, theirs={'a': 1},
            expected={'a': 1})),
        ('this process removes a key', dict(
            base={'a': 1, 'b': 2}, ours={'a': 1}, theirs={'a': 1, 'b': 2},
            expected={'a': 1})),
        ('both change the same key', dict(
            base={'a': 1}, ours={'a': 2}, theirs={'a': 3},
            expected={'a': 2})),
        ('each process changes a different mapping entry', dict(
            base={'gridData': {'1': {'command_obj': b'one'}}},
            ours={'gridData': {'1': {'command_obj': b'one'},
                               '2': {'command_obj': b'two'}}},
            theirs={'gridData': {}},
            expected={'gridData': {'2': {'command_obj': b'two'}}})),
        ('both change the same mapping entry', dict(
            base={'gridData': {'1': {'command_obj': b'old'}}},
            ours={'gridData': {'1': {'command_obj': b'ours'}}},
            theirs={'gridData': {'1': {'command_obj': b'theirs'},
                                 '3': {'command_obj': b'three'}}},
            expected={'gridData': {'1': {'command_obj': b'ours'},
                                   '3': {'command_obj': b'three'}}})),
        ('another process creates the first mapping entry', dict(
            base={}, ours={'erd': {'7': 'erd_a'}}, theirs={'erd': {'8': 'b'}},
            expected={'erd': {'7': 'erd_a', '8': 'b'}})),
        ('a value with no equality counts as changed here', dict(
            base={'a': _NoEquality()}, ours={'a': _OPAQUE}, theirs={'a': 3},
            expected={'a': _OPAQUE})),
    ]

    def setUp(self):
        unittest.TestCase.setUp(self)

    def runTest(self):
        ours = dict(self.ours)
        mappings = {k: v for k, v in ours.items() if isinstance(v, dict)}

        _merge_session_data(ours, self.base, self.theirs)

        self.assertEqual(ours, self.expected)
        # Code holding a reference to a mapping sees the merged entries.
        for key, value in mappings.items():
            self.assertIs(ours[key], value)


class TestCachedSessionPicksUpOtherProcessWrites(
        _SessionDirMixin, BaseTestGenerator):
    """A cached session takes in another process's changes on its next
    request, keeps its own, and is not marked as needing a write."""

    scenarios = [('default', dict())]

    def runTest(self):
        stored = self.stored_session(
            {'_id': 'x', 'gridData': {'1': {'command_obj': b'one'}}})
        cache = CachingSessionManager(self.manager(), 10)
        other_process = self.manager()

        with Flask(__name__).test_request_context('/'):
            cached = cache.get(SID, stored.hmac_digest)
            # A change not yet written, as PGADMIN_SESSION_DISK_WRITE_DELAY
            # allows.
            cached['local'] = 'kept'
            cached.modified = False

            theirs = other_process.get(SID, stored.hmac_digest)
            theirs['gridData']['2'] = {'command_obj': b'two'}
            theirs['remote'] = 'seen'
            other_process.put(theirs)

            again = cache.get(SID, stored.hmac_digest)

        self.assertIs(again, cached)
        self.assertEqual(set(again['gridData']), {'1', '2'})
        self.assertEqual(again['remote'], 'seen')
        self.assertEqual(again['local'], 'kept')
        self.assertFalse(again.modified)


class TestSingleProcessReadsOnlyTheHeader(
        _SessionDirMixin, BaseTestGenerator):
    """With one process, a cache hit and a write never re-read the whole
    session file, and the file is replaced rather than left partial."""

    scenarios = [('default', dict())]

    def runTest(self):
        stored = self.stored_session({'_id': 'x', 'count': 1})
        manager = self.manager()
        cache = CachingSessionManager(manager, 10)

        with Flask(__name__).test_request_context('/'):
            cached = cache.get(SID, stored.hmac_digest)
            with patch.object(manager, '_read',
                              side_effect=AssertionError('full read')):
                self.assertIs(cache.get(SID, stored.hmac_digest), cached)
                cached['count'] = 2
                cache.put(cached)
                self.assertIs(cache.get(SID, stored.hmac_digest), cached)

        self.assertEqual(
            self.manager().get(SID, stored.hmac_digest)['count'], 2)
        self.assertEqual(
            sorted(os.listdir(self.tmpdir)),
            sorted([SID] + (
                [session_module._SESSION_WRITE_LOCK]
                if session_module.fcntl else [])))


class TestCleanupSkipsLockAndVanishedFiles(
        _SessionDirMixin, BaseTestGenerator):
    """Cleanup keeps the write lock, removes expired files, and carries on
    past a temporary file that put() renamed away mid-listing."""

    scenarios = [('default', dict())]

    def runTest(self):
        names = ['expired', 'vanished', session_module._SESSION_WRITE_LOCK]
        for name in names:
            with open(os.path.join(self.tmpdir, name), 'w'):
                pass
            os.utime(os.path.join(self.tmpdir, name), (0, 0))

        real_stat = os.stat

        def stat(path, *args, **kwargs):
            if path.endswith('vanished'):
                raise FileNotFoundError(path)
            return real_stat(path, *args, **kwargs)

        app = Flask(__name__)
        app.config['SESSION_DB_PATH'] = self.tmpdir
        with app.app_context(), \
                patch.object(session_module, 'LAST_CHECK_SESSION_FILES',
                             None), \
                patch('pgadmin.utils.session.os.stat', side_effect=stat):
            session_module.cleanup_session_files()

        self.assertEqual(
            sorted(os.listdir(self.tmpdir)),
            sorted(['vanished', session_module._SESSION_WRITE_LOCK]))


# Run by each worker process: load the session once, as a process's cache
# would, wait until every worker has loaded it, then keep changing its own
# gridData entries and its own top-level key from that copy.
_WORKER = r'''
import sys
import config  # noqa: F401 (pgadmin expects config to be imported first)
from pgadmin.utils.session import FileBackedSessionManager

path, secret, sid, digest, worker, iterations = sys.argv[1:7]
manager = FileBackedSessionManager(path, secret, 0)
session = manager.get(sid, digest)
assert 'old-' + worker in session['gridData'], dict(session)
print('ready', flush=True)
sys.stdin.readline()
for i in range(int(iterations)):
    grid = session['gridData']
    grid.pop('old-' + worker, None)
    grid['%s-%d' % (worker, i)] = {'command_obj': b'x'}
    session['gridData'] = grid
    session['worker-' + worker] = i
    manager.put(session)
'''


class TestSeparateProcessesKeepEveryUpdate(
        _SessionDirMixin, BaseTestGenerator):
    """Processes writing the same session at once lose none of each
    other's changes."""

    scenarios = [('default', dict(workers=4, iterations=25))]

    def runTest(self):
        if session_module.fcntl is None:
            self.skipTest("No lock between processes without fcntl")

        stored = self.stored_session({
            '_id': 'x',
            'gridData': {'old-%d' % w: {'command_obj': b'old'}
                         for w in range(self.workers)},
        })
        web_dir = os.path.dirname(os.path.abspath(config.__file__))
        env = dict(os.environ, PYTHONPATH=web_dir)

        procs = [
            subprocess.Popen(
                [sys.executable, '-c', _WORKER, self.tmpdir, SECRET, SID,
                 stored.hmac_digest, str(w), str(self.iterations)],
                cwd=web_dir, env=env, text=True, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for w in range(self.workers)
        ]
        try:
            for p in procs:
                self.assertEqual(p.stdout.readline().strip(), 'ready',
                                 p.stderr.read() if p.poll() else '')
            for p in procs:
                p.stdin.write('go\n')
                p.stdin.flush()
            for p in procs:
                _, err = p.communicate(timeout=120)
                self.assertEqual(p.returncode, 0, err)
        finally:
            for p in procs:
                if p.poll() is None:
                    p.kill()
                    p.communicate()

        final = self.manager().get(SID, stored.hmac_digest)
        self.assertEqual(
            set(final['gridData']),
            {'%d-%d' % (w, i) for w in range(self.workers)
             for i in range(self.iterations)})
        for w in range(self.workers):
            self.assertEqual(final['worker-%d' % w], self.iterations - 1)
