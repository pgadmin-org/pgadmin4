/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

const TICK_INTERVAL = 1000;

// Measures how long we have been waiting for the pgAdmin server to start.
// This counts ticks rather than comparing clock times, because the server
// can't make any progress while the computer is asleep, so that time must not
// count towards the connection timeout. A sleep of any length adds no more
// than a single tick.
export class StartupTimer {
  // 'limit' is how long to wait, in milliseconds.
  constructor(limit) {
    this.limit = limit;
    this.waited = 0;
    this.intervalID = setInterval(() => {
      this.waited += TICK_INTERVAL;
    }, TICK_INTERVAL);
  }

  // How much of the limit has been used, where 1 or more means it has lapsed.
  get progress() {
    return this.waited / this.limit;
  }

  get expired() {
    return this.waited >= this.limit;
  }

  stop() {
    clearInterval(this.intervalID);
  }
}
