##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""The PGD replication routes must enforce the second factor.

They used a plain login_required, so a session that had passed the
password but not the second factor could still read the cluster data. They
now use the MFA-aware pga_login_required, which redirects such a session to
/mfa/validate. This drives one of the routes with MFA enabled and
registered but the session not yet validated, and asserts the redirect.
"""

from unittest.mock import patch

import config
from pgadmin.utils.route import BaseTestGenerator


class PgdReplicationRequiresMfaTestCase(BaseTestGenerator):
    """A logged-in session that has not passed the second factor must be
    redirected to validate, not served the PGD data."""

    # One route per decorated endpoint is enough: they share the decorator.
    scenarios = [
        ('cluster_nodes requires the second factor',
         dict(url='/dashboard/pgd/cluster_nodes/1')),
        ('raft_status requires the second factor',
         dict(url='/dashboard/pgd/raft_status/1')),
        ('charts requires the second factor',
         dict(url='/dashboard/pgd/charts/1')),
        ('outgoing requires the second factor',
         dict(url='/dashboard/pgd/outgoing/1')),
        ('incoming requires the second factor',
         dict(url='/dashboard/pgd/incoming/1')),
    ]

    def setUp(self):
        if not config.SERVER_MODE:
            self.skipTest(
                'MFA enforcement is only exercisable in server mode; '
                'desktop mode auto-authenticates every request.')

        # Other tests switch MFA off and do not restore it (the MFA suite
        # does, in tearDownClass, and it runs before this package), so set
        # what this test needs and put the previous values back afterwards.
        for name, value in (('MFA_ENABLED', True),
                            ('MFA_SUPPORTED_METHODS', ['authenticator'])):
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def runTest(self):
        # The test client is logged in, but has not passed the second
        # factor. With MFA enabled and a method registered, the MFA-aware
        # decorator must send it to validate before running the route.
        with self.tester.session_transaction() as sess:
            sess['mfa_authenticated'] = False

        with patch('pgadmin.authenticate.mfa.utils.'
                   'user_supported_mfa_methods',
                   return_value={'authenticator': object()}):
            response = self.tester.get(self.url, follow_redirects=False)

        self.assertEqual(
            response.status_code, 302,
            '{0} must redirect an un-validated session; got {1}.'.format(
                self.url, response.status_code))
        self.assertIn('/mfa/validate', response.headers.get('Location', ''))

    def tearDown(self):
        # Restore the validated state for the rest of the suite.
        with self.tester.session_transaction() as sess:
            sess['mfa_authenticated'] = True
