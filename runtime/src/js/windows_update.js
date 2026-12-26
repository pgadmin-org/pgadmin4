/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// In-app updates on Windows. Electron's autoUpdater only supports
// Squirrel.Windows there, whilst pgAdmin ships an Inno Setup installer, so the
// app downloads that installer, checks it, and runs it silently to upgrade the
// existing installation in place.
//
// The app keeps running until the installer asks it to close, which it only
// does once Windows has let it make changes. Declining the User Account
// Control prompt therefore leaves the app as it was. See the in-app update
// code in pkg/win32/installer.iss.in for the other half of this.

import { execFile, spawn } from 'child_process';
import { createHash } from 'crypto';
import fs from 'fs';
import path from 'path';
import { Readable } from 'stream';
import { pipeline } from 'stream/promises';

// The subjects of the certificates that releases are signed with, exactly as
// Windows shows them. An update signed by anybody else is refused, so if the
// subject changes when the certificate is renewed, the new one must be added
// here in a release that is still signed with the old one. See 'Renewing the
// certificate' in pkg/win32/SIGNING.md.
export const TRUSTED_SIGNERS = [
  'CN=Open Source Developer David Page, O=Open Source Developer, L=Faringdon, C=GB',
];

// Command line options that the installer starts the app with.
export const QUIT_FOR_UPDATE_ARG = '--quit-for-update';
export const UPDATE_INSTALLED_ARG = '--update-installed';
export const UPDATE_FAILED_ARG = '--update-failed';

const UPDATE_DIR_PREFIX = 'pgadmin4-update-';

// Give up on a download that has received nothing for this long.
const STALL_TIMEOUT = 60 * 1000;

// The scripts take their input from the environment rather than having it
// added to them, so no path can be mistaken for part of the script.
const SCOPE_SCRIPT = `
$ErrorActionPreference = 'Stop'
$dir = $env:PGADMIN_INSTALL_DIR.TrimEnd('\\')
foreach ($scope in @(@('HKLM:', 'ALLUSERS'), @('HKCU:', 'CURRENTUSER'))) {
  $key = Get-ItemProperty -LiteralPath ($scope[0] + '\\Software\\pgAdmin 4') -ErrorAction SilentlyContinue
  if ($key.InstallPath -and $key.InstallPath.TrimEnd('\\') -eq $dir) { $scope[1]; break }
}`;

const SIGNATURE_SCRIPT = `
$ErrorActionPreference = 'Stop'
$sig = Get-AuthenticodeSignature -LiteralPath $env:PGADMIN_UPDATE_FILE
@{status = [string]$sig.Status; subject = $sig.SignerCertificate.Subject} | ConvertTo-Json -Compress`;

// Run a script with the PowerShell that is part of Windows, and return what
// it wrote to stdout.
export function runPowerShell(script, extraEnv = {}) {
  // If pgAdmin was started from PowerShell 7 this names that version's
  // modules, which Windows PowerShell cannot load.
  const env = Object.fromEntries(Object.entries(process.env)
    .filter(([key]) => key.toUpperCase() !== 'PSMODULEPATH'));
  const powershell = path.join(process.env.SystemRoot || 'C:\\Windows',
    'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');

  return new Promise((resolve, reject) => {
    execFile(powershell, ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script], {
      env: {...env, ...extraEnv},
      windowsHide: true,
      timeout: 2 * 60 * 1000,
    }, (err, stdout, stderr) => {
      if (err) {
        reject(new Error(`PowerShell failed: ${stderr || err.message}`));
      } else {
        resolve(stdout.trim());
      }
    });
  });
}

// The application version integer is [X]XYYZZ, where X is the major version.
// The installer only upgrades in place within a major version.
export function isSameMajorVersion(currentVersionInt, newVersionInt) {
  return Math.floor(currentVersionInt / 10000) === Math.floor(newVersionInt / 10000);
}

// Get the hash from the file published alongside the installer, which is in
// the format written by sha256sum: the hash, optionally followed by the name
// of the file it is for.
export function parseSha256File(text, fileName) {
  const match = /^([0-9a-f]{64})(?:[ \t]+\*?(\S+))?\s*$/i.exec(text);
  if (!match || (match[2] && match[2] !== fileName)) {
    throw new Error(`The published SHA-256 hash of ${fileName} is not valid.`);
  }
  return match[1].toLowerCase();
}

async function hashFile(file) {
  const hash = createHash('sha256');
  await pipeline(fs.createReadStream(file), hash);
  return hash.digest('hex');
}

export class WindowsUpdater {
  // installDir: the directory pgAdmin is installed in.
  // downloadRoot: a directory that only the user can write to.
  // launchEnv: the environment to run the installer, and so the updated app, in.
  // fetch: normally Electron's net.fetch, which uses the system's proxy settings.
  constructor({ installDir, downloadRoot, launchEnv, fetch, log,
    powerShell = runPowerShell, spawnProcess = spawn, stallTimeout = STALL_TIMEOUT }) {
    Object.assign(this, { installDir, downloadRoot, launchEnv, fetch, log,
      powerShell, spawnProcess, stallTimeout });
    this.update = null;
    this.busy = false;
  }

  // Whether this copy of pgAdmin was installed for all users or only the
  // current one, as the installer option that selects the same again. It is
  // null if the installer did not put it here, when it cannot be updated.
  getInstallScope() {
    this.installScope ??= this.powerShell(SCOPE_SCRIPT, { PGADMIN_INSTALL_DIR: this.installDir })
      .then((scope) => ['ALLUSERS', 'CURRENTUSER'].includes(scope) ? scope : null)
      .catch((err) => {
        this.log(`Unable to find how pgAdmin was installed: ${err.message}`);
        return null;
      });
    return this.installScope;
  }

  isReady() {
    return this.update !== null;
  }

  // Remove installers left by earlier runs. One that has just been used may
  // still be running, so this keeps trying for about a minute.
  async removeOldDownloads() {
    try {
      const names = (await fs.promises.readdir(this.downloadRoot))
        .filter((name) => name.startsWith(UPDATE_DIR_PREFIX));
      await Promise.all(names.map((name) => this.removeDir(path.join(this.downloadRoot, name))));
    } catch (err) {
      this.log(`Unable to look for old updates: ${err.message}`);
    }
  }

  async removeDir(dir) {
    try {
      await fs.promises.rm(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 1000 });
    } catch (err) {
      this.log(`Unable to remove ${dir}: ${err.message}`);
    }
  }

  // Fetch a URL and pass the response to consume(), giving up if nothing is
  // received for a while.
  async request(url, consume) {
    const controller = new AbortController();
    let timer;
    const progress = () => {
      clearTimeout(timer);
      timer = setTimeout(() => controller.abort(new Error(`Timed out downloading ${url}`)),
        this.stallTimeout);
    };

    progress();
    try {
      const response = await this.fetch(url, { signal: controller.signal, cache: 'no-store' });
      if (!response.ok) {
        throw new Error(`Downloading ${url} failed with HTTP status ${response.status}`);
      }
      return await consume(response, progress, controller.signal);
    } catch (err) {
      throw controller.signal.aborted ? controller.signal.reason : err;
    } finally {
      clearTimeout(timer);
    }
  }

  // Download the installer for a new version and check it. Throws if there is
  // any reason not to use it.
  async download({ auto_update_url, upgrade_version, upgrade_version_int, current_version_int }) {
    if (this.busy) {
      throw new Error('An update is already in progress.');
    }
    this.busy = true;
    let dir;
    try {
      if (!/^\d+\.\d+(-[a-z0-9]+)?$/i.test(upgrade_version)) {
        throw new Error(`Unexpected version number: ${upgrade_version}`);
      }
      if (new URL(auto_update_url).protocol !== 'https:') {
        throw new Error(`Updates must be downloaded over HTTPS, not from ${auto_update_url}`);
      }
      if (upgrade_version_int <= current_version_int ||
          !isSameMajorVersion(current_version_int, upgrade_version_int)) {
        throw new Error(`Version ${upgrade_version} cannot be installed over this one.`);
      }
      if (!await this.getInstallScope()) {
        throw new Error('pgAdmin was not installed by its Windows installer.');
      }

      const fileName = `pgadmin4-${upgrade_version}-x64.exe`;
      const url = `${auto_update_url.replace(/\/+$/, '')}/${fileName}`;
      const sha256 = await this.request(`${url}.sha256`,
        async (response) => parseSha256File(await response.text(), fileName));

      await fs.promises.mkdir(this.downloadRoot, { recursive: true });
      dir = await fs.promises.mkdtemp(path.join(this.downloadRoot, UPDATE_DIR_PREFIX));
      const file = path.join(dir, fileName);
      await this.request(url, (response, progress, signal) => pipeline(
        Readable.fromWeb(response.body),
        async function* (chunks) {
          for await (const chunk of chunks) {
            progress();
            yield chunk;
          }
        },
        fs.createWriteStream(file, { flags: 'wx' }),
        { signal },
      ));

      const update = { dir, file, sha256 };
      await this.verify(update);
      this.update = update;
    } catch (err) {
      if (dir) await this.removeDir(dir);
      throw err;
    } finally {
      this.busy = false;
    }
  }

  // Check that the installer is the one that was published, and that we
  // signed it.
  async verify({ file, sha256 }) {
    const actual = await hashFile(file);
    if (actual !== sha256) {
      throw new Error(`The SHA-256 hash of ${file} is ${actual}, but should be ${sha256}.`);
    }

    const { status, subject } = JSON.parse(
      await this.powerShell(SIGNATURE_SCRIPT, { PGADMIN_UPDATE_FILE: file }));
    if (status !== 'Valid' || !TRUSTED_SIGNERS.includes(subject)) {
      throw new Error(`The signature of ${file} is not acceptable: ${status}, signed by ${subject}`);
    }
  }

  // Run the downloaded installer. If all is well this does not return, as the
  // installer asks the app to close and then starts the new version. It throws
  // if the installer gives up first, such as when the user declines the User
  // Account Control prompt, in which case the update can be tried again.
  async install() {
    if (!this.update || this.busy) {
      throw new Error('There is no update ready to install.');
    }
    this.busy = true;
    try {
      // It may have been downloaded some time ago, so check it again.
      try {
        await this.verify(this.update);
      } catch (err) {
        const { dir } = this.update;
        this.update = null;
        await this.removeDir(dir);
        throw err;
      }

      const scope = await this.getInstallScope();
      // /SILENT shows a progress window, unlike /VERYSILENT, so that the user
      // knows not to start the app again while its files are being replaced.
      // Stopping part way through would leave it unusable, hence /NOCANCEL.
      const args = ['/SILENT', '/NOCANCEL', '/SUPPRESSMSGBOXES', '/NORESTART', '/LOG', `/${scope}`, '/INAPPUPDATE=1'];
      this.log(`Running ${this.update.file} ${args.join(' ')}`);
      const code = await new Promise((resolve, reject) => {
        // Detached, as the installer has to outlive the app. It is not run
        // in the current directory because that is one it has to replace.
        const installer = this.spawnProcess(this.update.file, args, {
          cwd: this.update.dir,
          env: this.launchEnv,
          detached: true,
          stdio: 'ignore',
        });
        installer.on('error', reject);
        installer.on('exit', resolve);
        installer.unref();
      });
      throw new Error(`The installer exited with code ${code} without updating pgAdmin.`);
    } finally {
      this.busy = false;
    }
  }
}
