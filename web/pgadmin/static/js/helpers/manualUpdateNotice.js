/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import gettext from 'sources/gettext';
import pgAdmin from 'sources/pgadmin';

// Tell the user about a new version that they have to download themselves,
// because this installation cannot be updated from within the app or an
// attempt to do so did not work.
export function showManualUpdateNotice({current_version, product_name, upgrade_version, download_url}) {
  // Render as plain text so the server-supplied download URL
  // cannot inject markup into the notification body.
  pgAdmin.Browser.notifier.warningText(
    gettext('You are currently running version %s of %s, however the current version is %s.', current_version, product_name, upgrade_version)
    + '\n\n'
    + gettext('For more information, please visit: %s', download_url),
    null
  );
}
