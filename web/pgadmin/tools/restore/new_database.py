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
