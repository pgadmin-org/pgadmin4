##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Helpers for restoring a backup into a new database."""

import os
import re
import subprocess

from flask import render_template
from flask_babel import gettext as _

ARCHIVE = 'archive'
PLAIN = 'plain'


class ArchiveInspectionError(Exception):
    """pg_restore could not read the file; the message says why."""


def parse_list_output(text):
    """Return the dbname from a pg_restore --list header, or None."""
    header = []
    for line in text.splitlines():
        if not line.startswith(';'):
            break
        header.append(line)
    match = re.search(r'^;\s+dbname: (.*?)\r?$', '\n'.join(header), re.M)
    return match.group(1) if match else None


def inspect_archive(utility, file_arg, pass_fds=(), timeout=10):
    """Return (ARCHIVE, dbname) or (PLAIN, None) for a backup file."""
    try:
        result = subprocess.run(
            [utility, '--list', file_arg], capture_output=True, text=True,
            timeout=timeout, pass_fds=pass_fds,
            env={**os.environ, 'LC_ALL': 'C'})
    except subprocess.TimeoutExpired:
        raise ArchiveInspectionError(
            _('Timed out reading the backup file.'))
    if result.returncode == 0:
        return ARCHIVE, parse_list_output(result.stdout)
    if 'text format dump' in result.stderr:
        return PLAIN, None
    raise ArchiveInspectionError(result.stderr.strip())


TARGET_MODE_NEW = 'new_database'
PATH_CREATE = 'create'
PATH_PRECREATE = 'precreate'


def choose_path(fmt, archive_dbname, target):
    """Return PATH_CREATE only when an archive was made from the target."""
    if fmt == ARCHIVE and archive_dbname == target:
        return PATH_CREATE
    return PATH_PRECREATE


def adjust_options(data, path, maintenance_db):
    """Return a copy of data with the options that cannot apply removed."""
    adjusted = dict(data)
    target = data['database']
    on_create = path == PATH_CREATE
    adjusted.update(
        include_create_database=on_create,
        clean=False,
        if_exists=False,
        only_data=False,
        single_transaction=False if on_create
        else data.get('single_transaction', False),
        database=maintenance_db if on_create else target,
        target_database=target,
    )
    return adjusted


class CatalogQueryError(Exception):
    """A catalog query failed; the message is the server's error."""


class Refusal(Exception):
    """The target database cannot be restored into as requested."""

    def __init__(self, reason, message, extra=None):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.extra = extra or {}


def lookup_target(conn, name):
    """Return {'oid', 'datistemplate'} for a database, or None."""
    status, res = conn.execute_dict(
        'SELECT oid, datistemplate FROM pg_catalog.pg_database '
        'WHERE datname = %(name)s', {'name': name})
    if not status:
        raise CatalogQueryError(res)
    if not res['rows']:
        return None
    row = res['rows'][0]
    return {'oid': row['oid'], 'datistemplate': row['datistemplate']}


def count_other_sessions(conn, oid, exclude_pid):
    """Count sessions on a database other than ours and exclude_pid."""
    sql = 'SELECT count(*) FROM pg_catalog.pg_stat_activity ' \
        'WHERE datid = %(oid)s AND pid <> pg_catalog.pg_backend_pid()'
    params = {'oid': oid}
    if exclude_pid is not None:
        sql += ' AND pid <> %(exclude)s'
        params['exclude'] = exclude_pid
    status, res = conn.execute_scalar(sql, params)
    if not status:
        raise CatalogQueryError(res)
    return int(res)


def _as_oid(value):
    """Return value as a positive oid, or None if it is not one."""
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is int and value > 0:
        return value
    return None


def validate_target(conn, target, maintenance_db, replace, confirmed_oid,
                    exclude_pid):
    """Return the oid of the database to drop, or None if the target does
    not exist. Raises Refusal when the restore must not go ahead."""
    found = lookup_target(conn, target)
    if found is None:
        return None
    oid = found['oid']

    if target == maintenance_db:
        raise Refusal('protected', _(
            'The database "{0}" cannot be replaced here, because pgAdmin '
            'uses it as the maintenance database.').format(target))
    if found['datistemplate']:
        raise Refusal('protected', _(
            'The database "{0}" cannot be replaced, because it is a '
            'template database.').format(target))
    if not replace:
        raise Refusal('exists', _(
            'The database "{0}" already exists.').format(target))
    if _as_oid(confirmed_oid) != oid:
        raise Refusal('needs_confirmation', _(
            'Confirm that the database "{0}" should be dropped and '
            'replaced.').format(target), {'oid': oid})

    sessions = count_other_sessions(conn, oid, exclude_pid)
    if sessions:
        raise Refusal('sessions', _(
            'The database "{0}" has {1} other session(s) connected, which '
            'may include open Query Tool or View Data tabs on it. Close '
            'them and try again.').format(target, sessions),
            {'sessions': sessions})
    return oid


def _template_path(manager):
    return 'databases/sql/#{0}#'.format(manager.version)


def drop_target(conn, manager, oid, name):
    """Drop the database the user confirmed, by oid and name.

    Raises Refusal if it is gone or has a different oid since phase 1, and
    RuntimeError with the server's message if DROP fails.
    """
    found = lookup_target(conn, name)
    if found is None or found['oid'] != oid:
        raise Refusal('needs_confirmation', _(
            'The database "{0}" changed since it was checked. Confirm '
            'again.').format(name),
            {'oid': found['oid']} if found else {})

    # DROP fails while pgAdmin's own Object Explorer connection is open.
    manager.release(database=name)

    status, res = conn.execute_scalar(render_template(
        '/'.join([_template_path(manager), 'delete.sql']),
        datname=name, conn=conn))
    if not status:
        raise RuntimeError(res)
    manager.db_info.pop(oid, None)


def create_target(conn, manager, name):
    """Create an empty database from template0; RuntimeError on failure."""
    status, res = conn.execute_scalar(render_template(
        '/'.join([_template_path(manager), 'create.sql']),
        data={'name': name, 'template': 'template0', 'is_template': False},
        conn=conn))
    if not status:
        raise RuntimeError(res)
