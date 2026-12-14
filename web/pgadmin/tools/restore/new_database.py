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
import sys

from flask import render_template
from flask_babel import gettext as _

ARCHIVE = 'archive'
PLAIN = 'plain'


class ArchiveInspectionError(Exception):
    """pg_restore could not read the file; the message says why."""


def _list_header_field(text, field):
    header = []
    for line in text.splitlines():
        if not line.startswith(';'):
            break
        header.append(line)
    match = re.search(r'^;\s+' + field + r': (.*?)\r?$', '\n'.join(header),
                      re.M)
    return match.group(1) if match else None


def parse_list_output(text):
    """Return the dbname from a pg_restore --list header, or None."""
    return _list_header_field(text, 'dbname')


def parse_list_format(text):
    """Return the archive format (CUSTOM, TAR or DIRECTORY) from a
    pg_restore --list header, or None."""
    return _list_header_field(text, 'Format')


def inspect_archive(utility, file_arg, pass_fds=(), timeout=10):
    """Return (ARCHIVE, dbname, archive format) or (PLAIN, None, None) for
    a backup file."""
    try:
        result = subprocess.run(
            [utility, '--list', file_arg], capture_output=True, text=True,
            # Object names are in the archive's encoding, not ours.
            encoding='utf-8', errors='surrogateescape',
            timeout=timeout, pass_fds=pass_fds,
            env={**os.environ, 'LC_ALL': 'C'})
    except subprocess.TimeoutExpired:
        raise ArchiveInspectionError(
            _('Timed out reading the backup file.'))
    if result.returncode == 0:
        dbname = parse_list_output(result.stdout)
        try:
            dbname and dbname.encode('utf-8')
        except UnicodeEncodeError:
            # Not UTF-8: the user types the target name, as for Plain.
            dbname = None
        return ARCHIVE, dbname, parse_list_format(result.stdout)
    if 'text format dump' in result.stderr:
        return PLAIN, None, None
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
    # 'list' would turn the restore into pg_restore --list.
    adjusted.pop('list', None)
    # RestoreMessage needs every argument as text.
    if type(data.get('no_of_jobs')) is int:
        adjusted['no_of_jobs'] = str(data['no_of_jobs'])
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

    def __init__(self, reason, message, extra=None, status=409):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.extra = extra or {}
        self.status = status


def _job_count(value):
    """Return the requested number of jobs, 1 if none, or None if it is
    not a whole number of 1 or more."""
    if value is None or value == '':
        return 1
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is int and value > 0:
        return value
    return None


def check_options(data, archive_format, version):
    """Refuse options pg_restore would reject, or that would restore no
    schema into the new, empty database. data is adjust_options() output.
    """
    def refuse(message):
        raise Refusal('options', message, status=400)

    jobs = _job_count(data.get('no_of_jobs'))
    if jobs is None:
        refuse(_('Number of jobs must be a whole number of 1 or more.'))
    # pg_restore's own limit, on the host pgAdmin runs it on.
    max_jobs = 64 if sys.platform == 'win32' else 2147483647
    if jobs > max_jobs:
        refuse(_('Number of jobs cannot be more than {0}.').format(max_jobs))
    if jobs > 1 and archive_format == 'TAR':
        refuse(_('A tar format backup cannot be restored with more than one '
                 'job. Set Number of jobs to 1 or leave it empty.'))
    if jobs > 1 and data.get('single_transaction'):
        refuse(_('Single transaction cannot be used with more than one '
                 'job. Turn off Single transaction, or set Number of jobs '
                 'to 1.'))

    if (data.get('data') or data.get('post_data')) and \
            not data.get('pre_data'):
        refuse(_('A new database needs the Pre-data section. Turn on '
                 'Pre-data, or turn off every section to restore them '
                 'all.'))
    if version >= 180000:
        if data.get('only_statistics'):
            refuse(_('Only statistics cannot be restored into a new '
                     'database. Turn off Only statistics.'))
        if data.get('no_schema'):
            refuse(_('A new database needs the schema. Turn off Do not '
                     'save Schema.'))


# pg_dump -C writes CREATE DATABASE and \connect, -c adds DROP DATABASE,
# all before the first object; pg_dumpall labels its output. Reading the
# head of the file is enough for those, not for a hand-made file.
PLAIN_SCAN_BYTES = 1024 * 1024
_CLUSTER_DUMP = '-- PostgreSQL database cluster dump'
_DATABASE_STATEMENT = re.compile(r'\s*(CREATE|DROP)\s+DATABASE\b', re.I)
_CONNECT = re.compile(r'\s*\\(connect|c)(\s|$)')
_COPY_FROM_STDIN = re.compile(r'\s*COPY\b.*\bFROM\s+stdin\b', re.I)


def plain_head_changes_database(head):
    """True if the bytes at the start of a plain SQL file create, drop or
    connect to a database. Comment lines and COPY data are skipped."""
    in_copy = False
    for line in head.decode('utf-8', errors='replace').splitlines():
        if in_copy:
            in_copy = line != '\\.'
        elif line.startswith(_CLUSTER_DUMP):
            return True
        elif line.lstrip().startswith('--'):
            continue
        elif _DATABASE_STATEMENT.match(line) or _CONNECT.match(line):
            return True
        else:
            in_copy = bool(_COPY_FROM_STDIN.match(line))
    return False


def read_plain_head(utility_file, fd, size=PLAIN_SCAN_BYTES):
    """Read the start of the file the restore will use: from the open
    descriptor if there is one, without moving its offset, or by name."""
    if fd is not None:
        return os.pread(fd, size, 0)
    # Without O_BINARY, Windows stops reading at a Ctrl-Z byte.
    own_fd = os.open(utility_file,
                     os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) |
                     getattr(os, 'O_BINARY', 0))
    try:
        return os.read(own_fd, size)
    finally:
        os.close(own_fd)


def check_plain_file(utility_file, fd):
    """Refuse a plain SQL file that creates, drops or connects to a
    database: psql would run those statements before \\restrict stopped
    the \\connect, against whichever database they name."""
    try:
        head = read_plain_head(utility_file, fd)
    except OSError as e:
        raise Refusal('unreadable', e.strerror or _(
            'The backup file could not be read.'), status=400)
    if plain_head_changes_database(head):
        raise Refusal('plain_database', _(
            'This plain SQL file creates, drops or connects to its own '
            'database, so it cannot be restored into a new database. '
            'Restore it with psql instead, or make the backup without '
            'Include CREATE DATABASE statement.'), status=400)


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
    # DROP DATABASE stops autovacuum workers itself. backend_type is NULL
    # for other users' sessions without pg_read_all_stats.
    sql = 'SELECT count(*) FROM pg_catalog.pg_stat_activity ' \
        'WHERE datid = %(oid)s ' \
        "AND backend_type IS DISTINCT FROM 'autovacuum worker' " \
        'AND pid <> pg_catalog.pg_backend_pid()'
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


def check_create_privilege(conn, target, user='current_user'):
    """Refuse a role that cannot create the target, before anything is
    dropped. user is current_user or session_user."""
    status, res = conn.execute_scalar(
        'SELECT rolcreatedb OR rolsuper FROM pg_catalog.pg_roles '
        'WHERE rolname = ' + user)
    if not status:
        raise CatalogQueryError(res)
    if not res:
        raise Refusal('privilege', _(
            'The database "{0}" cannot be created, because the role used '
            'for this server lacks the CREATEDB privilege.').format(target),
            status=403)


def check_login_inherits_owner(conn, target):
    """Refuse, before any drop, a database owned by current_user that the
    utility's login cannot use: it could not create schemas, nor, from
    PostgreSQL 15, anything in public."""
    status, res = conn.execute_scalar(
        'SELECT pg_catalog.pg_has_role(session_user, current_user, '
        '\'USAGE\')')
    if not status:
        raise CatalogQueryError(res)
    if not res:
        raise Refusal('role', _(
            'The database "{0}" cannot be restored, because it would be '
            'owned by the role this server\'s connection runs as, and the '
            'user the restore logs in as does not inherit that role\'s '
            'privileges. Let the user inherit that role, or clear the '
            'server\'s Role setting.').format(target), status=403)


def check_restore_role(conn, target, role, path, version):
    """Refuse a pg_restore --role that would fail after the drop: one that
    does not exist, that the login role cannot SET ROLE to, or that cannot
    create the database when pg_restore creates it."""
    if not role:
        return
    # From PostgreSQL 16 a membership can be granted WITH SET FALSE.
    privilege = 'SET' if version >= 160000 else 'MEMBER'
    status, res = conn.execute_dict(
        'SELECT pg_catalog.pg_has_role(session_user, oid, \'{0}\') '
        'AS member, pg_catalog.pg_has_role(current_user, oid, \'{0}\') '
        'AS can_own, rolcreatedb OR rolsuper AS can_create '
        'FROM pg_catalog.pg_roles WHERE rolname = %(role)s'.format(privilege),
        {'role': role})
    if not status:
        raise CatalogQueryError(res)
    row = res['rows'][0] if res['rows'] else None
    if row is None or not row['member']:
        raise Refusal('role', _(
            'The restore cannot run as role "{0}", because it does not '
            'exist or the user this server logs in as cannot SET ROLE to '
            'it.').format(role), status=403)
    if path == PATH_CREATE and not row['can_create']:
        raise Refusal('privilege', _(
            'The database "{0}" cannot be created as role "{1}", because '
            'that role lacks the CREATEDB privilege.').format(target, role),
            status=403)
    # CREATE DATABASE ... OWNER is checked against current_user.
    if path == PATH_PRECREATE and not row['can_own']:
        raise Refusal('role', _(
            'The database "{0}" cannot be created with role "{1}" as its '
            'owner, because the role used for this server cannot SET ROLE '
            'to it.').format(target, role), status=403)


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


def create_target(conn, manager, name, owner=None):
    """Create an empty database from template0; RuntimeError on failure."""
    # From PostgreSQL 15 only the owner can create in the public schema.
    status, res = conn.execute_scalar(render_template(
        '/'.join([_template_path(manager), 'create.sql']),
        data={'name': name, 'template': 'template0', 'is_template': False,
              'datowner': owner},
        conn=conn))
    if not status:
        raise RuntimeError(res)
