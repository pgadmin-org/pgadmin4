/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// Build the query string for misc.upgrade_check. The desktop runtime knows
// the architecture of the app being run and how it was installed, and says
// when in-app updates must not be offered (Intel Macs, which later releases
// are not built for, and copies on Windows that its installer did not put
// there); the server then answers with the plain 'new version available' response and
// its download link instead of the auto-update one.
export async function getUpgradeCheckParams(triggerUpdateCheck = false) {
  let autoUpdateDisabled = false;
  if (typeof window.electronUI?.isAutoUpdateDisabled === 'function') {
    try {
      autoUpdateDisabled = await window.electronUI.isAutoUpdateDisabled();
    } catch (error) {
      console.error('Error asking the runtime whether auto-update is disabled', error);
    }
  }
  let params = '?trigger_update_check=' + triggerUpdateCheck;
  if (autoUpdateDisabled === true) {
    params += '&auto_update_disabled=true';
  }
  return params;
}
