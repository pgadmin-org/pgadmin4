##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Implements pgAdmin4 User validity."""

from functools import wraps
from flask_security import login_required


def pga_login_required(func):
    import pgadmin.authenticate.mfa.utils as mfa_utils

    # Every view function is wrapped by this, over 1,300 of them, so add the
    # checks when a view is called instead of keeping a chain of wrappers for
    # each view.
    @wraps(func)
    def wrapper(*args, **kwargs):
        return mfa_utils.mfa_required(func)(*args, **kwargs)

    return wrapper
