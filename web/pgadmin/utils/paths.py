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
    # session files) as their storage directory.
    if ret_un in ('.', '..'):
        ret_un = 'pga_user_' + ret_un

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

    # Rename an old-style storage directory, if the new style doesn't exist
    if os.path.exists(old_storage_dir) and not os.path.exists(storage_dir):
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
