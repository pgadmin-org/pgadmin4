/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { test, beforeEach, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'crypto';
import { EventEmitter } from 'events';
import fs from 'fs';
import os from 'os';
import path from 'path';
import {
  TRUSTED_SIGNERS, WindowsUpdater, isSameMajorVersion, parseSha256File,
} from '../src/js/windows_update.js';

const INSTALLER = 'the installer';
const SHA256 = createHash('sha256').update(INSTALLER).digest('hex');
const BASE_URL = 'https://example.com/windows';
const FILE_NAME = 'pgadmin4-9.22-x64.exe';
const UPDATE = {
  auto_update_url: BASE_URL,
  upgrade_version: '9.22',
  upgrade_version_int: 92200,
  current_version_int: 92100,
};

let root;
let state;

beforeEach(() => {
  root = fs.mkdtempSync(path.join(os.tmpdir(), 'pgadmin-update-test-'));
  state = {
    scope: 'ALLUSERS',
    signature: { status: 'Valid', subject: TRUSTED_SIGNERS[0] },
    files: {
      [`${BASE_URL}/${FILE_NAME}`]: INSTALLER,
      [`${BASE_URL}/${FILE_NAME}.sha256`]: `${SHA256}  ${FILE_NAME}\n`,
    },
    requests: [],
    spawned: [],
  };
});

afterEach(() => {
  fs.rmSync(root, { recursive: true, force: true });
});

const updateDirs = () => fs.readdirSync(root).filter((name) => name.startsWith('pgadmin4-update-'));

function makeUpdater(overrides = {}) {
  return new WindowsUpdater({
    installDir: 'C:\\Program Files\\pgAdmin 4',
    downloadRoot: root,
    launchEnv: { ORIGINAL: 'yes' },
    log: () => {},
    fetch: async (url) => {
      state.requests.push(url);
      return url in state.files ? new Response(state.files[url]) : new Response('', { status: 404 });
    },
    powerShell: async (_script, env) => {
      if (env.PGADMIN_INSTALL_DIR) return state.scope;
      assert.ok(fs.existsSync(env.PGADMIN_UPDATE_FILE));
      return JSON.stringify(state.signature);
    },
    spawnProcess: (file, args, options) => {
      const child = new EventEmitter();
      child.unref = () => {};
      state.spawned.push({ file, args, options, child });
      setTimeout(() => child.emit(...(state.outcome ?? ['exit', 2])));
      return child;
    },
    ...overrides,
  });
}

async function assertRefused(updater, update, message) {
  await assert.rejects(updater.download(update), message);
  assert.equal(updater.isReady(), false);
  assert.equal(updater.busy, false);
  assert.deepEqual(updateDirs(), [], 'nothing is left behind');
}

test('the hash file is accepted with or without a file name', () => {
  assert.equal(parseSha256File(`${SHA256}  ${FILE_NAME}\n`, FILE_NAME), SHA256);
  assert.equal(parseSha256File(`${SHA256.toUpperCase()} *${FILE_NAME}\r\n`, FILE_NAME), SHA256);
  assert.equal(parseSha256File(SHA256, FILE_NAME), SHA256);
});

test('a hash file that is malformed or for another file is refused', () => {
  for (const text of ['', '<html></html>', SHA256.slice(1), `${SHA256}0`, `${SHA256}  other.exe`]) {
    assert.throws(() => parseSha256File(text, FILE_NAME), /is not valid/);
  }
});

test('major versions are compared', () => {
  assert.equal(isSameMajorVersion(92100, 92200), true);
  assert.equal(isSameMajorVersion(92100, 100000), false);
  assert.equal(isSameMajorVersion(100000, 100100), true);
});

test('a good update is downloaded and becomes ready', async () => {
  const updater = makeUpdater();
  await updater.download({ ...UPDATE, auto_update_url: `${BASE_URL}/` });
  assert.equal(updater.isReady(), true);
  assert.equal(fs.readFileSync(updater.update.file, 'utf8'), INSTALLER);
  assert.equal(path.basename(updater.update.file), FILE_NAME);
  assert.equal(updateDirs().length, 1);
});

test('an installer that does not match its hash is refused', async () => {
  state.files[`${BASE_URL}/${FILE_NAME}`] = 'something else';
  await assertRefused(makeUpdater(), UPDATE, /SHA-256 hash/);
});

test('an installer without a hash is refused before it is downloaded', async () => {
  delete state.files[`${BASE_URL}/${FILE_NAME}.sha256`];
  await assertRefused(makeUpdater(), UPDATE, /HTTP status 404/);
  assert.deepEqual(state.requests, [`${BASE_URL}/${FILE_NAME}.sha256`]);
});

test('an installer that is unsigned, tampered with or signed by somebody else is refused', async () => {
  for (const signature of [
    { status: 'NotSigned', subject: null },
    { status: 'HashMismatch', subject: TRUSTED_SIGNERS[0] },
    { status: 'Valid', subject: 'CN=Somebody Else, C=GB' },
    { status: 'Valid', subject: `O="${TRUSTED_SIGNERS[0]}", C=GB` },
  ]) {
    state.signature = signature;
    await assertRefused(makeUpdater(), UPDATE, /signature/);
  }
});

test('nothing is requested for an update that must not be installed', async () => {
  const updater = makeUpdater();
  await assertRefused(updater, { ...UPDATE, auto_update_url: 'http://example.com' }, /HTTPS/);
  await assertRefused(updater, { ...UPDATE, upgrade_version: '9.22/../../x' }, /version number/);
  await assertRefused(updater, { ...UPDATE, upgrade_version_int: 100000 }, /cannot be installed/);
  await assertRefused(updater, { ...UPDATE, upgrade_version_int: 92100 }, /cannot be installed/);
  state.scope = '';
  await assertRefused(makeUpdater(), UPDATE, /was not installed by/);
  assert.deepEqual(state.requests, []);
});

test('in-app updates are unavailable if the installation cannot be examined', async () => {
  const updater = makeUpdater({ powerShell: async () => { throw new Error('blocked'); } });
  assert.equal(await updater.getInstallScope(), null);
});

test('a download that stalls is given up on', async () => {
  const updater = makeUpdater({
    stallTimeout: 50,
    fetch: async (url) => url.endsWith('.sha256') ? new Response(SHA256) :
      new Response(new ReadableStream({ start: (c) => c.enqueue(new TextEncoder().encode('the')) })),
  });
  await assertRefused(updater, UPDATE, /Timed out/);
});

test('a slow download that keeps going is not given up on', async () => {
  const updater = makeUpdater({
    stallTimeout: 200,
    fetch: async (url) => url.endsWith('.sha256') ? new Response(SHA256) :
      new Response(new ReadableStream({
        async start(c) {
          for (const char of INSTALLER) {
            await new Promise((resolve) => setTimeout(resolve, 30));
            c.enqueue(new TextEncoder().encode(char));
          }
          c.close();
        },
      })),
  });
  await updater.download(UPDATE);
  assert.equal(updater.isReady(), true);
});

test('only one download runs at a time', async () => {
  const updater = makeUpdater();
  const first = updater.download(UPDATE);
  await assert.rejects(updater.download(UPDATE), /already in progress/);
  await first;
  assert.equal(updater.isReady(), true);
});

test('the installer is run to match the existing installation', async () => {
  for (const scope of ['ALLUSERS', 'CURRENTUSER']) {
    state.scope = scope;
    state.spawned = [];
    const updater = makeUpdater();
    await updater.download(UPDATE);
    await assert.rejects(updater.install(), /exited with code 2/);

    const [{ file, args, options }] = state.spawned;
    assert.equal(file, updater.update.file);
    assert.deepEqual(args, ['/SILENT', '/NOCANCEL', '/SUPPRESSMSGBOXES', '/NORESTART', '/LOG', `/${scope}`, '/INAPPUPDATE=1']);
    assert.equal(options.detached, true);
    assert.deepEqual(options.env, { ORIGINAL: 'yes' });
    assert.equal(options.cwd, updater.update.dir);
  }
});

test('an update can be tried again after the UAC prompt is declined', async () => {
  const updater = makeUpdater();
  await updater.download(UPDATE);
  await assert.rejects(updater.install(), /exited with code 2/);
  assert.equal(updater.isReady(), true);
  assert.equal(updater.busy, false);
  await assert.rejects(updater.install(), /exited with code 2/);
  assert.equal(state.spawned.length, 2);
});

test('a failure to start the installer is reported', async () => {
  state.outcome = ['error', new Error('spawn EACCES')];
  const updater = makeUpdater();
  await updater.download(UPDATE);
  await assert.rejects(updater.install(), /EACCES/);
  assert.equal(updater.busy, false);
});

test('an installer that was changed after it was downloaded is not run', async () => {
  const updater = makeUpdater();
  await updater.download(UPDATE);
  fs.writeFileSync(updater.update.file, 'malware');
  await assert.rejects(updater.install(), /SHA-256 hash/);
  assert.deepEqual(state.spawned, []);
  assert.equal(updater.isReady(), false);
  assert.deepEqual(updateDirs(), []);
});

test('there is nothing to install before an update is downloaded', async () => {
  await assert.rejects(makeUpdater().install(), /no update ready/);
  assert.deepEqual(state.spawned, []);
});

test('only old updates are removed', async () => {
  fs.mkdirSync(path.join(root, 'pgadmin4-update-old'));
  fs.writeFileSync(path.join(root, 'pgadmin4-update-old', FILE_NAME), INSTALLER);
  fs.mkdirSync(path.join(root, 'something-else'));
  await makeUpdater().removeOldDownloads();
  assert.deepEqual(fs.readdirSync(root), ['something-else']);
});
