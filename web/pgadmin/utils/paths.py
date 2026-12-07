##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
#########################################################################

"""This file contains functions fetching different utility paths."""

import os
import unicodedata

from flask import current_app, url_for
from flask_security import current_user
from werkzeug.exceptions import InternalServerError
from pgadmin.utils.constants import MY_STORAGE
from pgadmin.model import User

PGADMIN_PATH = '~/.pgadmin/'


def preprocess_username(un):
    ret_un = un
    if len(ret_un) == 0 or ret_un[0].isdigit():
        ret_un = 'pga_user_' + un

    ret_un = ret_un.replace('@', '_') \
        .replace('/', 'slash') \
        .replace('\\', 'slash')

    # The result is used as a directory name beneath the storage root, so
    # it must never be '.' or '..'. Usernames from LDAP, OAuth2, Kerberos
    # and webserver authentication are not validated by pgAdmin, and a
    # user called '..' would otherwise be given the parent of the storage
    # root (usually DATA_DIR, holding the configuration database and the
    # session files) as their storage directory. Windows drops trailing
    # dots and spaces from a directory name, so a name of nothing but
    # those ('...', ' ') would be the storage root there too. The dots
    # and spaces are spelled out, as the slashes are: keeping them
    # ('pga_user_.', 'pga_user_..') would still make 'pga_user_' of both on
    # Windows, and two different users would share a directory.
    if ret_un and not ret_un.strip('. '):
        ret_un = 'pga_user_' + ret_un.replace('.', 'dot') \
            .replace(' ', 'space')

    return ret_un


def _is_user_storage_dir(storage_root, storage_dir):
    """
    Return True if storage_dir is a directory directly beneath
    storage_root, so that a username can never resolve to a storage
    directory outside the storage root, or to the root itself.
    """
    root = os.path.normpath(os.path.abspath(storage_root))
    path = os.path.normpath(os.path.abspath(storage_dir))
    return os.path.dirname(path) == root and \
        os.path.basename(path) not in ('', '.', '..')


def _check_user_storage_dir(storage_root, storage_dir):
    """Raise an error unless storage_dir is beneath storage_root."""
    if not _is_user_storage_dir(storage_root, storage_dir):
        raise InternalServerError(
            'The storage directory for this user is not within the '
            'storage root.'
        )


def _normalize_dir_name(name):
    """Normalize a storage-directory leaf name the way a filesystem can
    normalize or fold it on disk, so that two spellings comparing unequal
    as plain strings, but landing on the same directory once created,
    still compare equal here. This is Unicode canonical caseless
    matching (decompose, fold case, recompose), not plain case folding:
    folding case before decomposing can turn two characters that are
    *not* canonically equivalent into ones that are (for example the
    long s 'ſ' case-folds to 's', so a name built from 'ſ' plus a
    combining accent would wrongly compare equal to one spelled with the
    precomposed accented letter if case were folded first).

    - Decompose (NFD), fold case, then recompose (NFC), in that order:
      a filesystem can store names in a decomposed form (for example
      HFS+), so an accented character pgAdmin spells with a precomposed
      codepoint must still compare equal to the same character spelled
      as a base letter plus a combining mark -- and case folding must
      happen on the decomposed form for that equivalence to hold for
      every letter, not just the ones without a case-folding quirk.
    - Strip trailing dots and spaces: the Win32 API silently drops them
      when a directory is created, regardless of filesystem, so on
      Windows 'jdoe.' and 'jdoe ' both end up naming the same directory
      as 'jdoe'.
    - Fold case, as before: the default filesystem on Windows and macOS
      is case-insensitive, so 'jdoe' and 'JDoe' are the same directory
      there.
    """
    name = unicodedata.normalize('NFD', name).casefold()
    return unicodedata.normalize('NFC', name).rstrip('. ')


def _old_storage_dir_is_listed(old_storage_dir):
    """
    Return True only if old_storage_dir's exact leaf name -- not some
    other spelling the filesystem folds onto the same directory -- is
    the name of an entry in its parent. Errors are treated as "not
    listed", so that the caller (which refuses the rename when this
    returns False) fails closed.

    os.path.exists() follows whatever folding the filesystem itself
    applies: case, Unicode normalization, trailing dots/spaces, and on
    Windows a legacy 8.3 short name. _normalize_dir_name() only mirrors
    the foldings this code already knows about, so a filesystem detail
    it does not model (an 8.3 alias, or a Unicode equivalence the
    normalizer gets the order wrong on) can still make exists() report
    True for a name nothing was ever created with. Listing the parent
    directory and matching the exact string sidesteps that entirely:
    whatever name is actually on disk is the name that comes back from
    the listing, regardless of how the filesystem would resolve some
    other spelling of it.
    """
    parent, leaf = os.path.split(old_storage_dir)
    try:
        with os.scandir(parent) as entries:
            return any(entry.name == leaf for entry in entries)
    except OSError:
        current_app.logger.exception(
            'Unable to list the parent of storage directory %s.',
            old_storage_dir
        )
        return False


_DELETED_OWNER_MARKER = '.pgadmin_deleted_owner'


def mark_old_storage_dir_deleted(storage_dir, username):
    """Leave a marker in username's old-style storage directory, if it
    still exists, when their account is deleted.

    Without this, a deleted user's old-style directory is still on disk
    and still passes _old_storage_dir_is_claimed() (which only checks
    *current* users), so a later account that normalizes to the same
    old-style name would otherwise have it silently renamed into their
    own new-style directory -- handing them the deleted user's files.
    The marker makes get_storage_directory() refuse that rename instead
    of needing an administrator to move or remove the directory first.

    Best-effort: a failure here must not stop the account from being
    deleted, so errors are logged, not raised.
    """
    if not storage_dir:
        return
    old_dir = os.path.join(
        storage_dir.decode('utf-8') if hasattr(storage_dir, 'decode')
        else storage_dir,
        preprocess_username(username.split('@')[0])
    )
    if not os.path.isdir(old_dir):
        return
    try:
        with open(os.path.join(old_dir, _DELETED_OWNER_MARKER), 'a'):
            pass
    except OSError:
        current_app.logger.exception(
            'Unable to mark storage directory %s as belonging to a '
            'deleted account.', old_dir
        )


def _old_storage_dir_owner_was_deleted(old_storage_dir):
    """Return True if old_storage_dir was marked, by
    mark_old_storage_dir_deleted(), as belonging to a deleted account."""
    return os.path.exists(
        os.path.join(old_storage_dir, _DELETED_OWNER_MARKER))


def _old_storage_dir_is_claimed(user, old_storage_dir):
    """
    Return True if any user other than the given one could own the
    old-style storage directory, in which case it must not be renamed.

    Old-style directory names (pgAdmin 4.3 and earlier) were derived from
    the part of the username before the '@', so 'jdoe@a.example' and
    'jdoe@b.example' share one, and it is also the current directory name
    of a user called 'jdoe' (as LDAP, Kerberos, OAuth2 and webserver
    authentication can create). Renaming it would hand that user's files
    to whoever happened to ask first. Errors are treated as a claim, so
    that the rename fails closed.

    Names are compared normalized (see _normalize_dir_name()), because on
    a case-insensitive filesystem (the default on Windows and macOS) the
    old-style name 'jdoe' is the same directory as the storage directory
    of a user called 'JDoe', and Windows and macOS can also fold a name
    by stripping trailing dots/spaces or by Unicode normalization. This
    only catches different *usernames* that land on one directory; a
    single username spelled in a way that fools the filesystem into
    treating it as someone else's directory is instead caught by
    _old_storage_dir_is_listed(), which the caller checks first.
    """
    old_name = _normalize_dir_name(os.path.basename(old_storage_dir))
    try:
        for other in User.query.all():
            if other.username == user.username:
                continue
            if old_name in (
                _normalize_dir_name(preprocess_username(other.username)),
                _normalize_dir_name(preprocess_username(
                    other.username.split('@')[0]))
            ):
                return True
    except Exception:
        current_app.logger.exception(
            'Unable to check the owners of storage directory %s.',
            old_storage_dir
        )
        return True
    return False


def get_storage_directory(user=current_user, shared_storage=''):
    # Don't move this import statement to the top of the file,
    # it throws circular import error.
    import config
    if config.SERVER_MODE is not True:
        return None

    is_shared_storage = False
    if shared_storage != MY_STORAGE and shared_storage:
        is_shared_storage = True
        selected_dir = [sdir for sdir in config.SHARED_STORAGE if
                        sdir['name'] == shared_storage]
        storage_dir = None
        if len(selected_dir) > 0:
            the_dir = selected_dir[0]['path']
            storage_dir = the_dir
    else:
        storage_dir = getattr(
            config, 'STORAGE_DIR',
            os.path.join(
                os.path.realpath(
                    os.path.expanduser(PGADMIN_PATH)
                ), 'storage'
            )
        )

    if storage_dir is None:
        return None

    username = preprocess_username(user.username.split('@')[0])

    # Figure out the old-style storage directory name
    old_storage_dir = os.path.join(
        storage_dir.decode('utf-8') if hasattr(storage_dir, 'decode')
        else storage_dir,
        username
    )

    username = preprocess_username(user.username)

    if is_shared_storage:
        # Figure out the new style storage directory name
        storage_dir = os.path.join(
            storage_dir.decode('utf-8') if hasattr(storage_dir, 'decode')
            else storage_dir
        )
    else:
        # Figure out the new style storage directory name
        storage_root = storage_dir.decode('utf-8') \
            if hasattr(storage_dir, 'decode') else storage_dir
        storage_dir = os.path.join(storage_root, username)
        _check_user_storage_dir(storage_root, storage_dir)
        _check_user_storage_dir(storage_root, old_storage_dir)

    # Rename an old-style storage directory, if the new style doesn't
    # exist. Shared storage is not per-user, so there is nothing to
    # migrate there.
    if not is_shared_storage and old_storage_dir != storage_dir and \
            os.path.exists(old_storage_dir) and \
            not os.path.exists(storage_dir):
        if not _old_storage_dir_is_listed(old_storage_dir):
            current_app.logger.warning(
                'Not renaming storage directory %s to %s for user %s, as '
                'its exact name could not be confirmed present in its '
                'parent directory (this can mean the filesystem folds '
                'some other name onto it, or that its parent could not '
                'be listed). Move the directory manually if it does '
                'belong to this user.',
                old_storage_dir, storage_dir, user.username
            )
        elif _old_storage_dir_owner_was_deleted(old_storage_dir):
            current_app.logger.warning(
                'Not renaming storage directory %s to %s for user %s, as '
                'it belonged to a since-deleted account. Move the '
                'directory manually if it does belong to this user.',
                old_storage_dir, storage_dir, user.username
            )
        elif _old_storage_dir_is_claimed(user, old_storage_dir):
            current_app.logger.warning(
                'Not renaming storage directory %s to %s for user %s, as '
                'the old-style name may belong to another user. Move the '
                'directory manually if it does belong to this user.',
                old_storage_dir, storage_dir, user.username
            )
        else:
            current_app.logger.warning(
                'Renaming storage directory %s to %s.',
                old_storage_dir, storage_dir
            )
            os.rename(old_storage_dir, storage_dir)

    if not os.path.exists(storage_dir):
        os.makedirs(storage_dir, int('700', 8))

    return storage_dir


def init_app():
    # Don't move this import statement to the top of the file,
    # it throws circular import error.
    import config
    if config.SERVER_MODE is not True:
        return None

    storage_dir = getattr(
        config, 'STORAGE_DIR',
        os.path.join(
            os.path.realpath(
                os.path.expanduser(PGADMIN_PATH)
            ), 'storage'
        )
    )

    if storage_dir and not os.path.isdir(storage_dir):
        if os.path.exists(storage_dir):
            raise InternalServerError(
                'The path specified for the storage directory is not a '
                'directory.'
            )
        os.makedirs(storage_dir, int('700', 8))

    if storage_dir and not os.access(storage_dir, os.W_OK | os.R_OK):
        raise InternalServerError(
            'The user does not have permission to read and write to the '
            'specified storage directory.'
        )


def get_cookie_path():
    cookie_root_path = '/'
    pgadmin_root_path = url_for('browser.index')
    if pgadmin_root_path != '/browser/':
        cookie_root_path = pgadmin_root_path.replace(
            '/browser/', ''
        )
    return cookie_root_path


def create_users_storage_directory():
    """
    This function is used to iterate through all the users and
    create users directory if not already created.
    """
    # Don't move this import statement to the top of the file,
    # it throws circular import error.
    import config
    if not config.SERVER_MODE:
        return None

    users = User.query.all()

    for usr in users:
        username = preprocess_username(usr.username)

        storage_dir = getattr(
            config, 'STORAGE_DIR',
            os.path.join(
                os.path.realpath(
                    os.path.expanduser(PGADMIN_PATH)
                ), 'storage'
            )
        )

        if storage_dir is None:
            return None

        storage_root = storage_dir.decode('utf-8') \
            if hasattr(storage_dir, 'decode') else storage_dir
        storage_dir = os.path.join(storage_root, username)
        if not _is_user_storage_dir(storage_root, storage_dir):
            current_app.logger.error(
                'Not creating a storage directory for user %s, as it '
                'would not be within the storage root.', usr.username
            )
            continue

        if not os.path.exists(storage_dir):
            os.makedirs(storage_dir, int('700', 8))
