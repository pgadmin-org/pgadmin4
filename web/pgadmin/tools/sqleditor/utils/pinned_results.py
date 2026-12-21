##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Temporary, read-only Query Tool results owned by a live connection."""

import json
import sys
import threading
import weakref

from flask_babel import gettext

import config
from pgadmin.utils.ajax import DataTypeJSONEncoder


# The driver releases the physical connection on disconnect, logout and
# idle-session cleanup. Do not retain it, its cursors or the Flask session.
_results = weakref.WeakKeyDictionary()
_lock = threading.Lock()


class PinError(Exception):
    """Report a refused or expired pin without affecting Data Output."""


def _check_budget(owner, pins):
    """Include in-flight snapshots in both worker-local byte limits."""
    if config.MAX_PINNED_RESULTS <= 0:
        raise PinError(gettext('Pinning query results is disabled.'))
    if len(pins) >= config.MAX_PINNED_RESULTS:
        raise PinError(gettext(
            'Close a pinned result first. '
            'You can pin up to %(limit)s results.',
            limit=config.MAX_PINNED_RESULTS))
    worker = user = 0
    for group in _results.values():
        for key, (size, _) in group.items():
            worker += size
            if key[0] == owner[0]:
                user += size
    return min(config.MAX_PINNED_RESULT_BYTES,
               config.MAX_PINNED_BYTES_PER_USER - user,
               config.MAX_PINNED_BYTES_PER_WORKER - worker)


def _capture(rows, count, limit):
    """Use the same encoding as Data Output and charge per-row overhead."""
    # Allow for the index, execution key and tuple references. Reject very
    # large row counts before reading the first batch from the cursor.
    size = 1024 + count * 16
    too_large = gettext('Not enough memory to pin this result.')
    if size + count * sys.getsizeof(b'[]') > limit:
        raise PinError(too_large)

    stored = []
    for row in rows:
        encoded = json.dumps(row, cls=DataTypeJSONEncoder,
                             separators=(',', ':')).encode('utf-8')
        size += sys.getsizeof(encoded)
        if size > limit:
            raise PinError(too_large)
        stored.append(encoded)
    if len(stored) != count:
        raise PinError(gettext('The query result is no longer available.'))
    return size, tuple(stored)


def pin(conn, owner, result_id):
    """Reserve capacity before reading. Publish only a complete result."""
    connection = conn.conn
    if connection is None:
        raise PinError(gettext('The query result is no longer available.'))
    key = (*owner, result_id)
    with _lock:
        pins = _results.setdefault(connection, {})
        if key in pins:
            if pins[key][1] is None:
                raise PinError(gettext('This result is being pinned.'))
            return
        limit = _check_budget(owner, pins)
        if limit <= 0:
            raise PinError(gettext('Not enough memory to pin this result.'))
        pins[key] = (limit, None)

    try:
        with conn.result_rows(result_id) as (rows, count):
            snapshot = _capture(rows, count, limit)
        with _lock:
            if conn.conn is not connection:
                raise PinError(gettext('The query result is unavailable.'))
            pins[key] = snapshot
    finally:
        with _lock:
            if pins.get(key, (0, None))[1] is None:
                pins.pop(key, None)


def remove(conn, owner, result_id):
    """Closing a tab twice is harmless."""
    connection = conn.conn
    if connection is not None:
        with _lock:
            pins = _results.get(connection, {})
            key = (*owner, result_id)
            if pins.get(key, (0, None))[1] is not None:
                pins.pop(key)


def window(conn, owner, result_id, first, last):
    """Return a one-based inclusive window and the original row count."""
    connection = conn.conn
    with _lock:
        pins = _results.get(connection, {}) if connection else {}
        _, rows = pins.get((*owner, result_id), (0, None))
        if rows is None:
            raise PinError(gettext('The pinned result is unavailable.'))
    if first < 1 or last < first or first > max(1, len(rows)):
        raise PinError(gettext('Invalid row range.'))
    return [json.loads(row) for row in rows[first - 1:last]], len(rows)
