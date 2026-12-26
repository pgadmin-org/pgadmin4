/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { app, autoUpdater, ipcMain, net } from 'electron';
import path from 'path';
import { refreshMenus } from './menu.js';
import * as misc from './misc.js';
import { isAutoUpdateDisabled } from './auto_update_support.js';
import { WindowsUpdater } from './windows_update.js';

// The environment the app was started with, as it is changed later on for the
// pgAdmin server.
const launchEnv = { ...process.env };

const windowsUpdater = process.platform === 'win32' ? new WindowsUpdater({
  // The app is <install directory>\runtime\pgAdmin4.exe
  installDir: path.dirname(path.dirname(process.execPath)),
  downloadRoot: process.env.LOCALAPPDATA || app.getPath('temp'),
  launchEnv,
  fetch: (...args) => net.fetch(...args),
  log: (message) => misc.writeServerLog(`[Auto-Updater]: ${message}`),
}) : null;

// The details of the update being installed, for the notice that is shown if
// it cannot be.
let windowsUpdateData = null;

// This function stores the flags in configStore that are needed
// for auto-update and refreshes menus
export function updateConfigAndMenus(event, configStore, pgAdminMainScreen, menuCallbacks) {
  const flags = {
    'update-available': { update_downloading: true },
    'update-not-available': { update_downloading: false },
    'update-downloaded': { update_downloading: false, update_downloaded: true },
    'error-close': { update_downloading: false, update_downloaded: false },
  };
  const flag = flags[event];
  if (flag) {
    Object.entries(flag).forEach(([k, v]) => configStore.set(k, v));
    refreshMenus(pgAdminMainScreen, configStore, menuCallbacks);
  }
}

// This function registers autoUpdater event listeners ONCE
function registerAutoUpdaterEvents({ pgAdminMainScreen, configStore, menuCallbacks }) {
  autoUpdater.on('checking-for-update', () => {
    misc.writeServerLog('[Auto-Updater]: Checking for update.');
  });

  autoUpdater.on('update-available', () => {
    updateConfigAndMenus('update-available', configStore, pgAdminMainScreen, menuCallbacks);
    misc.writeServerLog('[Auto-Updater]: Update downloading.');
    pgAdminMainScreen.webContents.send('notifyAppAutoUpdate', { update_downloading: true });
  });

  autoUpdater.on('update-not-available', () => {
    updateConfigAndMenus('update-not-available', configStore, pgAdminMainScreen, menuCallbacks);
    misc.writeServerLog('[Auto-Updater]: No update available.');
    pgAdminMainScreen.webContents.send('notifyAppAutoUpdate', { no_update_available: true });
  });

  autoUpdater.on('update-downloaded', () => {
    updateConfigAndMenus('update-downloaded', configStore, pgAdminMainScreen, menuCallbacks);
    misc.writeServerLog('[Auto-Updater]: Update downloaded.');
    pgAdminMainScreen.webContents.send('notifyAppAutoUpdate', { update_downloaded: true });
  });

  autoUpdater.on('error', (message) => {
    updateConfigAndMenus('error-close', configStore, pgAdminMainScreen, menuCallbacks);
    misc.writeServerLog(`[Auto-Updater]: ${message}`);
    pgAdminMainScreen.webContents.send('notifyAppAutoUpdate', { error: true, errMsg: message });
  });
}

// Whether this copy of the app cannot be updated from within the app, so that
// the 'new version available' notice should be shown instead.
export async function isInAppUpdateUnavailable() {
  return isAutoUpdateDisabled() ||
    (windowsUpdater !== null && !await windowsUpdater.getInstallScope());
}

// Shows the 'new version available' notice, with its download link, in place
// of an in-app update that did not work.
export function showManualUpdateNotice(pgAdminMainScreen, data) {
  pgAdminMainScreen.webContents.send('notifyAppAutoUpdate', {
    manual_update: true,
    current_version: data.current_version,
    upgrade_version: data.upgrade_version,
    product_name: data.product_name,
    download_url: data.download_url,
  });
}

// Downloads an update on Windows, reporting progress as autoUpdater's events
// do on macOS.
async function downloadWindowsUpdate({ pgAdminMainScreen, configStore, menuCallbacks }, data) {
  const report = (event, message) => {
    if (pgAdminMainScreen.isDestroyed()) return;
    updateConfigAndMenus(event, configStore, pgAdminMainScreen, menuCallbacks);
    if (message) pgAdminMainScreen.webContents.send('notifyAppAutoUpdate', message);
  };

  // The update can be offered again after it was downloaded, or while it is
  // being, so say where it has got to.
  if (windowsUpdater.isReady()) {
    report('update-downloaded', { update_downloaded: true });
    return;
  } else if (windowsUpdater.busy) {
    report('update-available', { update_downloading: true });
    return;
  }

  windowsUpdateData = data;
  misc.writeServerLog('[Auto-Updater]: Update downloading.');
  report('update-available', { update_downloading: true });
  try {
    await windowsUpdater.download(data);
    misc.writeServerLog('[Auto-Updater]: Update downloaded.');
    report('update-downloaded', { update_downloaded: true });
  } catch (err) {
    misc.writeServerLog(`[Auto-Updater]: ${err.message}`);
    report('error-close');
    if (!pgAdminMainScreen.isDestroyed()) showManualUpdateNotice(pgAdminMainScreen, data);
  }
}

// Installs a downloaded update on Windows. The app is closed by the installer,
// not from here, so this only finishes if the update was not installed.
export async function installWindowsUpdate({ pgAdminMainScreen, configStore, menuCallbacks }) {
  if (windowsUpdater.busy || !windowsUpdater.isReady()) return;

  // Kept for the next start of the app, to report how the update went.
  configStore.set('pending_update', windowsUpdateData);
  try {
    await windowsUpdater.install();
  } catch (err) {
    misc.writeServerLog(`[Auto-Updater]: ${err.message}`);
    configStore.delete('pending_update');
    if (pgAdminMainScreen.isDestroyed()) return;
    if (!windowsUpdater.isReady()) {
      updateConfigAndMenus('error-close', configStore, pgAdminMainScreen, menuCallbacks);
    }
    showManualUpdateNotice(pgAdminMainScreen, windowsUpdateData);
  }
}

// Handles 'sendDataForAppUpdate' IPC event: updates config, refreshes menus, triggers update check, or installs update if requested.
function handleSendDataForAppUpdate({
  pgAdminMainScreen,
  configStore,
  menuCallbacks,
  baseUrl,
  UUID,
  forceQuitAndInstallUpdate,
}) {
  return (_, data) => {
    // Only update the auto-update enabled flag and refresh menus if the value has changed or is not set
    if (typeof data.check_for_updates !== 'undefined') {
      const currentFlag = configStore.get('auto_update_enabled');
      if (typeof currentFlag === 'undefined' || currentFlag !== data.check_for_updates) {
        configStore.set('auto_update_enabled', data.check_for_updates);
        refreshMenus(pgAdminMainScreen, configStore, menuCallbacks);
      }
    }
    // If auto-update is enabled, proceed with the update check
    if (
      data.auto_update_url &&
      data.upgrade_version &&
      data.upgrade_version_int &&
      data.current_version_int &&
      data.product_name
    ) {
      if (windowsUpdater) {
        downloadWindowsUpdate({ pgAdminMainScreen, configStore, menuCallbacks }, data);
        return;
      }
      const ftpUrl = encodeURIComponent(
        `${data.auto_update_url}/pgadmin4-${data.upgrade_version}-${process.arch}.zip`,
      );
      let serverUrl = `${baseUrl}/misc/auto_update/${data.current_version_int}/${data.upgrade_version}/${data.upgrade_version_int}/${data.product_name}/${ftpUrl}/?key=${UUID}`;

      try {
        autoUpdater.setFeedURL({ url: serverUrl });
        misc.writeServerLog('[Auto-Updater]: Initiating update check.');
        autoUpdater.checkForUpdates();
      } catch (err) {
        misc.writeServerLog('[Auto-Updater]: Error setting autoUpdater feed URL: ' + err.message);
        if (pgAdminMainScreen) {
          pgAdminMainScreen.webContents.send('notifyAppAutoUpdate', {
            error: true,
            errMsg: 'Failed to check for updates. Please try again later.',
          });
        }
        return;
      }
    }
    // If the user has requested to install the update immediately
    if (data.install_update_now) {
      forceQuitAndInstallUpdate();
    }
  };
}

export function setupAutoUpdater({
  pgAdminMainScreen,
  configStore,
  menuCallbacks,
  baseUrl,
  UUID,
  forceQuitAndInstallUpdate,
}) {
  // Only macOS and Windows are supported, and not Intel Macs, as later
  // releases are built for Apple Silicon only.
  if ((process.platform === 'darwin' || windowsUpdater) && !isAutoUpdateDisabled()) {
    if (windowsUpdater) {
      // A downloaded update is not kept when the app is closed, so ignore any
      // state left by a run that did not close normally.
      updateConfigAndMenus('error-close', configStore, pgAdminMainScreen, menuCallbacks);
      windowsUpdater.removeOldDownloads();
    } else {
      registerAutoUpdaterEvents({ pgAdminMainScreen, configStore, menuCallbacks });
    }
    ipcMain.on(
      'sendDataForAppUpdate',
      handleSendDataForAppUpdate({
        pgAdminMainScreen,
        configStore,
        menuCallbacks,
        baseUrl,
        UUID,
        forceQuitAndInstallUpdate,
      }),
    );
  }
}