/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// pgAdmin 9.21 is the last release built for Intel (x64) Macs, so a later
// release has no pgadmin4-<version>-x64.zip for the in-app updater to
// download. The upgrade check only sends the version, so the server and
// website cannot tell an Intel Mac from an Apple Silicon one; the runtime is
// what knows the architecture of the app being run (an Intel build running
// under Rosetta on Apple Silicon also reports x64, and has no update either).
// When this returns true, the app does not offer in-app updates and the
// renderer falls back to the plain 'new version available' notice.
export function isAutoUpdateDisabled(platform = process.platform, arch = process.arch) {
  return platform === 'darwin' && arch === 'x64';
}
