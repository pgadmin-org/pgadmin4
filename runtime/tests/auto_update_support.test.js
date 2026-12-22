/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { isAutoUpdateDisabled } from '../src/js/auto_update_support.js';

test('in-app updates are disabled on Intel macOS', () => {
  assert.equal(isAutoUpdateDisabled('darwin', 'x64'), true);
});

test('in-app updates are not disabled on Apple Silicon macOS', () => {
  assert.equal(isAutoUpdateDisabled('darwin', 'arm64'), false);
});

test('in-app updates are not disabled on Windows', () => {
  assert.equal(isAutoUpdateDisabled('win32', 'x64'), false);
  assert.equal(isAutoUpdateDisabled('win32', 'arm64'), false);
});

test('in-app updates are not disabled on Linux', () => {
  assert.equal(isAutoUpdateDisabled('linux', 'x64'), false);
});
