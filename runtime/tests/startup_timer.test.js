/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { test, beforeEach, afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { StartupTimer } from '../src/js/startup_timer.js';

const HOUR = 60 * 60 * 1000;

let clock;

// Time passing normally moves the clock on and runs timers, but during a
// sleep only the clock moves on.
const stayAwake = (ms) => {
  clock += ms;
  mock.timers.tick(ms);
};
const sleep = (ms) => {
  clock += ms;
};

beforeEach(() => {
  clock = 0;
  mock.method(Date, 'now', () => clock);
  mock.timers.enable({apis: ['setInterval']});
});

afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
});

test('the timer expires once the limit has been spent waiting', () => {
  const timer = new StartupTimer(180000);

  stayAwake(90000);
  assert.equal(timer.progress, 0.5);
  stayAwake(89000);
  assert.equal(timer.expired, false);
  stayAwake(1000);
  assert.equal(timer.expired, true);
});

test('time the computer spends asleep is not counted', () => {
  const timer = new StartupTimer(180000);
  stayAwake(10000);
  sleep(8 * HOUR);
  stayAwake(1000);
  assert.equal(timer.expired, false);

  // The server still gets the rest of the time allowed.
  stayAwake(168000);
  assert.equal(timer.expired, false);
  stayAwake(1000);
  assert.equal(timer.expired, true);
});

test('a stopped timer no longer counts', () => {
  const timer = new StartupTimer(180000);
  stayAwake(1000);
  timer.stop();
  stayAwake(HOUR);
  assert.equal(timer.expired, false);
});
