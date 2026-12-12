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
import fs from 'fs';
import os from 'os';
import path from 'path';
import { Buffer } from 'buffer';
import { RotatingLogFile, pruneOldLogs, readLogTail, rotatedLogFile } from '../src/js/log_file.js';

let dir;

beforeEach(() => {
  dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pgadmin-log-test-'));
});

afterEach(() => {
  fs.rmSync(dir, {recursive: true, force: true});
});

const logPath = (timestamp) => path.join(dir, `pgadmin4.${timestamp}.log`);

test('the log is rotated instead of growing past its limit', () => {
  const file = logPath(1000);
  const log = new RotatingLogFile(file, 100);

  for (let i = 0; i < 50; i++) {
    log.write(`line ${i}`);
  }

  assert.ok(fs.statSync(file).size <= 100);
  assert.ok(fs.statSync(rotatedLogFile(file)).size <= 100);
  assert.match(fs.readFileSync(file, 'utf8'), /line 49\n$/);

  log.remove();
  assert.equal(fs.existsSync(file), false);
  assert.equal(fs.existsSync(rotatedLogFile(file)), false);
});

test('reading the log returns only its tail, starting on a whole line', () => {
  const file = logPath(1000);
  fs.writeFileSync(file, 'first line\nsecond line\nthird line\n');

  assert.deepEqual(readLogTail(file, 1024), {
    text: 'first line\nsecond line\nthird line\n',
    exists: true,
    truncated: false,
    files: [file],
  });

  const tail = readLogTail(file, 20);
  assert.equal(tail.text, 'third line\n');
  assert.equal(tail.truncated, true);

  // A read that starts exactly at the beginning of a line keeps that line.
  const boundary = readLogTail(file, 23);
  assert.equal(boundary.text, 'second line\nthird line\n');
  assert.equal(boundary.truncated, true);
});

test('an entry larger than the limit is cut down to its end', () => {
  const file = logPath(1000);
  const log = new RotatingLogFile(file, 60);

  log.write('before');
  log.write('x'.repeat(100) + 'end of a long entry');

  const text = fs.readFileSync(file, 'utf8');
  assert.ok(Buffer.byteLength(text) <= 60);
  assert.match(text, /^\[Earlier part of a long entry omitted\]\nx*end of a long entry\n$/);
  assert.equal(fs.readFileSync(rotatedLogFile(file), 'utf8'), 'before\n');
});

test('reading a short log fills up from the rotated log', () => {
  const file = logPath(1000);
  fs.writeFileSync(rotatedLogFile(file), 'old one\nold two\n');
  fs.writeFileSync(file, 'new\n');

  const whole = readLogTail(file, 1024);
  assert.equal(whole.text, 'old one\nold two\nnew\n');
  assert.equal(whole.truncated, false);
  assert.deepEqual(whole.files, [rotatedLogFile(file), file]);

  const tail = readLogTail(file, 14);
  assert.equal(tail.text, 'old two\nnew\n');
  assert.equal(tail.truncated, true);
});

test('reading a missing log says so', () => {
  assert.equal(readLogTail(logPath(1000)).exists, false);
});

test('logs from earlier runs are pruned and cut down to size', () => {
  const current = logPath(5000);
  fs.writeFileSync(current, 'current\n');
  fs.writeFileSync(logPath(900), 'oldest\n');
  fs.writeFileSync(rotatedLogFile(logPath(900)), 'oldest rotated\n');
  fs.writeFileSync(logPath(2000), 'older\n');
  fs.writeFileSync(logPath(3000), 'x'.repeat(50) + '\nkept tail\n');
  fs.writeFileSync(logPath(4000), 'newest\n');
  fs.writeFileSync(path.join(dir, 'pgadmin4.log'), 'python log\n');

  pruneOldLogs(current, 2, 20);

  assert.deepEqual(fs.readdirSync(dir).sort(), [
    'pgadmin4.3000.log',
    'pgadmin4.4000.log',
    'pgadmin4.5000.log',
    'pgadmin4.log',
  ]);
  assert.equal(fs.readFileSync(logPath(3000), 'utf8'), 'kept tail\n');
  assert.equal(fs.readFileSync(current, 'utf8'), 'current\n');
});
