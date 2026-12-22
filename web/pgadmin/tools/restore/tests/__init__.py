##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import os
from unittest.mock import patch

_real_close = os.close

# Above any process's descriptor limit, so never a real descriptor.
FAKE_FD = 2 ** 30
FAKE_PATH = '/dev/fd/{0}'.format(FAKE_FD)


def patch_close(*fds):
    """The patch reaches every module, and the session store releases its
    lock with os.close, so any other descriptor is really closed."""
    return patch('pgadmin.tools.restore.os.close',
                 side_effect=lambda fd: None if fd in fds else _real_close(fd))
