/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// Size-limited handling of the desktop runtime's log file. The pgAdmin
// server's console output is appended to the log for as long as the app
// runs, so without a limit a server that keeps reporting errors can fill it
// with gigabytes of text, and reading all of that into the View Logs window
// freezes the app. This module has no Electron dependency so that it can be
// tested with plain Node.js.

import fs from 'fs';
import path from 'path';
import { Buffer } from 'buffer';

// Once the log would grow past this size it is renamed to '<log>.1',
// replacing any earlier one, and a new log is started.
export const MAX_LOG_SIZE = 10 * 1024 * 1024;

// The most that is read from the end of the log for display.
export const LOG_VIEW_SIZE = 1024 * 1024;

// How many logs left behind by earlier runs (normally because the app did
// not shut down cleanly) are kept when the app starts.
export const KEEP_PREVIOUS_LOGS = 3;

const LOG_FILE_PATTERN = /^pgadmin4\.(\d+)\.log(\.1)?$/;

export const rotatedLogFile = (logFile) => logFile + '.1';

const fileSize = (file) => {
  try {
    return fs.statSync(file).size;
  } catch {
    return 0;
  }
};

// Read up to maxBytes from the end of a file. If the read starts part way
// through a line, that partial line is dropped, which also avoids splitting
// a multi-byte UTF-8 character.
const readTailBuffer = (file, maxBytes) => {
  let fd;
  try {
    fd = fs.openSync(file, 'r');
  } catch {
    return {buffer: Buffer.alloc(0), truncated: false, exists: false};
  }

  try {
    const size = fs.fstatSync(fd).size;
    const start = Math.max(0, size - maxBytes);
    // Also read the byte before start, to see whether start begins a line.
    const readFrom = Math.max(0, start - 1);
    const buffer = Buffer.alloc(size - readFrom);
    const bytesRead = fs.readSync(fd, buffer, 0, buffer.length, readFrom);
    let result = buffer.subarray(0, bytesRead);

    if (start > 0) {
      const newline = result.indexOf('\n');
      result = newline === -1 ? Buffer.alloc(0) : result.subarray(newline + 1);
    }

    return {buffer: result, truncated: start > 0, exists: true};
  } finally {
    fs.closeSync(fd);
  }
};

// Read the most recent part of the log, at most maxBytes, taking the end of
// the rotated log as well when the current one is shorter than that.
export const readLogTail = (logFile, maxBytes = LOG_VIEW_SIZE) => {
  const current = readTailBuffer(logFile, maxBytes);
  const rotatedFile = rotatedLogFile(logFile);
  const hasRotated = fs.existsSync(rotatedFile);
  let rotated = {buffer: Buffer.alloc(0), truncated: hasRotated, exists: hasRotated};

  if (hasRotated && !current.truncated) {
    rotated = readTailBuffer(rotatedFile, maxBytes - current.buffer.length);
  }

  return {
    text: Buffer.concat([rotated.buffer, current.buffer]).toString('utf8'),
    exists: current.exists || rotated.exists,
    truncated: current.truncated || rotated.truncated,
    files: rotated.exists ? [rotatedFile, logFile] : [logFile],
  };
};

// Appends to a log file, rotating it once it reaches maxSize, so neither the
// log nor its rotated copy is ever larger than that.
export class RotatingLogFile {
  constructor(logFile, maxSize = MAX_LOG_SIZE) {
    this.logFile = logFile;
    this.maxSize = maxSize;
    this.size = null;
  }

  rotate() {
    try {
      fs.renameSync(this.logFile, rotatedLogFile(this.logFile));
    } catch {
      // If the log cannot be renamed (another program may have it open on
      // Windows), start it again rather than let it grow without limit.
      fs.writeFileSync(this.logFile, '');
    }
    this.size = 0;
  }

  write(data) {
    let text = Buffer.from(data + '\n');

    // Keep only the end of an entry too large for the log on its own.
    if (text.length > this.maxSize) {
      const marker = Buffer.from('[Earlier part of a long entry omitted]\n');
      let start = text.length - Math.max(0, this.maxSize - marker.length);
      // Do not start part way through a multi-byte UTF-8 character.
      while (start < text.length && (text[start] & 0xC0) === 0x80) {
        start++;
      }
      text = Buffer.concat([marker, text.subarray(start)]).subarray(0, this.maxSize);
    }
    const bytes = text.length;

    if (this.size === null) {
      this.size = fileSize(this.logFile);
    }

    if (this.size > 0 && this.size + bytes > this.maxSize) {
      this.rotate();
    }

    fs.appendFileSync(this.logFile, text);
    this.size += bytes;
  }

  remove() {
    fs.rmSync(this.logFile, {force: true});
    fs.rmSync(rotatedLogFile(this.logFile), {force: true});
    this.size = null;
  }
}

// Tidy up logs left behind by earlier runs in the directory holding
// currentLogFile: keep those from the newest 'keep' runs, cutting any that
// are larger than maxSize down to their last maxSize bytes, and delete the
// rest. This must only be called by the instance that holds the single
// instance lock, or it could remove the log of a running instance.
export const pruneOldLogs = (currentLogFile, keep = KEEP_PREVIOUS_LOGS,
  maxSize = MAX_LOG_SIZE) => {
  const dir = path.dirname(currentLogFile);
  const currentName = path.basename(currentLogFile);
  let names;

  try {
    names = fs.readdirSync(dir);
  } catch {
    return;
  }

  // Group the log and its rotated copy by the run's timestamp.
  const runs = new Map();
  names.forEach((name) => {
    const match = LOG_FILE_PATTERN.exec(name);
    if (!match || name === currentName ||
        name === rotatedLogFile(currentName)) {
      return;
    }
    if (!runs.has(match[1])) {
      runs.set(match[1], []);
    }
    runs.get(match[1]).push(path.join(dir, name));
  });

  // Newest first.
  const timestamps = [...runs.keys()].sort((a, b) => Number(b) - Number(a));

  timestamps.forEach((timestamp, index) => {
    runs.get(timestamp).forEach((file) => {
      try {
        if (index >= keep) {
          fs.rmSync(file, {force: true});
        } else if (fileSize(file) > maxSize) {
          fs.writeFileSync(file, readTailBuffer(file, maxSize).buffer);
        }
      } catch (e) {
        console.warn('Unable to tidy up old log file ' + file + '.', e);
      }
    });
  });
};
