/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

jest.mock('sources/pgadmin', () => ({
  __esModule: true,
  default: { Browser: { notifier: { error: jest.fn() } } },
}));

import pgAdmin from 'sources/pgadmin';
import {
  copyToClipboard as copyText, copyPromisedTextToClipboard,
  getFromClipboard as getCopiedText,
} from '../../pgadmin/static/js/clipboard';

/*
 * A closer model of BroadcastChannel than the global mock: a message goes to
 * every other channel of the same name, but not back to the sender.
 */
class FakeBroadcastChannel {
  static channels = [];

  constructor(name) {
    this.name = name;
    this.onmessage = null;
    FakeBroadcastChannel.channels.push(this);
  }

  postMessage(data) {
    FakeBroadcastChannel.channels
      .filter((c)=>c !== this && c.name === this.name)
      .forEach((c)=>c.onmessage?.({data: JSON.parse(JSON.stringify(data))}));
  }
}

/* Load a fresh copy of the module, as a new browser tab would. */
function openTab() {
  let mod;
  jest.isolateModules(()=>{
    mod = require('sources/clipboard');
  });
  return mod;
}

function storageValues() {
  const values = [];
  for(const storage of [localStorage, sessionStorage]) {
    for(let i = 0; i < storage.length; i++) {
      values.push(storage.getItem(storage.key(i)));
    }
  }
  return values.join('\n');
}

describe('clipboard', ()=>{
  let origBroadcastChannel;

  beforeEach(()=>{
    origBroadcastChannel = global.BroadcastChannel;
    global.BroadcastChannel = FakeBroadcastChannel;
    FakeBroadcastChannel.channels = [];
    localStorage.clear();
    sessionStorage.clear();
    Object.defineProperty(navigator, 'clipboard', {
      value: {writeText: jest.fn(()=>Promise.resolve())},
      configurable: true,
    });
  });

  afterEach(()=>{
    global.BroadcastChannel = origBroadcastChannel;
  });

  it('copies to the system clipboard and keeps a copy for paste, but not in browser storage', async ()=>{
    const tab = openTab();
    await tab.copyToClipboard('some text', {extra: {withHeaders: true}});
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith('some text');
    expect(tab.getFromClipboard()).toBe('some text');
    expect(tab.getClipboardExtra()).toEqual({withHeaders: true});
    expect(storageValues()).not.toContain('some text');
  });

  it('never keeps a value copied with persist false', async ()=>{
    const tab = openTab();
    const other = openTab();
    await tab.copyToClipboard('older text');
    await tab.copyToClipboard('Not-A-Real-Password-1', {persist: false});
    expect(navigator.clipboard.writeText).toHaveBeenLastCalledWith('Not-A-Real-Password-1');
    expect(tab.getFromClipboard()).toBeNull();
    expect(tab.getClipboardExtra()).toBeNull();
    /* The stale value is gone from the other tabs too. */
    expect(other.getFromClipboard()).toBeNull();
    expect(storageValues()).not.toContain('Not-A-Real-Password-1');

    /* A tab opened later has nothing to receive either. */
    expect(openTab().getFromClipboard()).toBeNull();
  });

  it('shares the copied value with other tabs, including ones opened later', async ()=>{
    const tab = openTab();
    const other = openTab();
    await tab.copyToClipboard('row data', {extra: {rows: '[{"a":1}]'}});
    expect(other.getFromClipboard()).toBe('row data');
    expect(other.getClipboardExtra()).toEqual({rows: '[{"a":1}]'});

    const later = openTab();
    expect(later.getFromClipboard()).toBe('row data');
  });

  it('clears the value in every tab and removes old localStorage keys', async ()=>{
    const tab = openTab();
    const other = openTab();
    await tab.copyToClipboard('row data');
    localStorage.setItem('clipboard', 'legacy');
    localStorage.setItem('copied-rows', '[]');
    localStorage.setItem('copied-with-headers', 'true');

    other.clearClipboard();
    expect(tab.getFromClipboard()).toBeNull();
    expect(other.getFromClipboard()).toBeNull();
    expect(localStorage.getItem('clipboard')).toBeNull();
    expect(localStorage.getItem('copied-rows')).toBeNull();
    expect(localStorage.getItem('copied-with-headers')).toBeNull();
  });

  it('removes values left in localStorage by older versions when loaded', ()=>{
    localStorage.setItem('clipboard', 'legacy');
    localStorage.setItem('copied-rows', '[]');
    openTab();
    expect(localStorage.getItem('clipboard')).toBeNull();
    expect(localStorage.getItem('copied-rows')).toBeNull();
  });

  it('still works without BroadcastChannel', async ()=>{
    global.BroadcastChannel = undefined;
    const tab = openTab();
    await tab.copyToClipboard('some text');
    expect(tab.getFromClipboard()).toBe('some text');
    tab.clearClipboard();
    expect(tab.getFromClipboard()).toBeNull();
  });
});

const readBlob = (blob) => new Promise((resolve) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result);
  reader.readAsText(blob);
});

describe('copyToClipboard result', () => {
  let writeText;

  beforeEach(() => {
    writeText = jest.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText }, configurable: true,
    });
    pgAdmin.Browser.notifier.error.mockClear();
  });

  it('resolves to true once the text is on the clipboard', async () => {
    await expect(copyText('SELECT 1')).resolves.toBe(true);
    expect(writeText).toHaveBeenCalledWith('SELECT 1');
    expect(getCopiedText()).toBe('SELECT 1');
  });

  it('forgets the previous copy before the clipboard write settles', async () => {
    await copyText('a\tb');
    let settle;
    writeText.mockReturnValue(new Promise((resolve) => { settle = resolve; }));
    const copied = copyText('| a |', {persist: false});
    expect(getCopiedText()).toBeNull();
    settle();
    await expect(copied).resolves.toBe(true);
  });

  it('reports failure when the clipboard write is rejected', async () => {
    writeText.mockRejectedValue(new Error('denied'));
    await expect(copyText('SELECT 1')).resolves.toBe(false);
    expect(pgAdmin.Browser.notifier.error).toHaveBeenCalled();
  });
});

describe('copyPromisedTextToClipboard', () => {
  let write, writeText, written;

  beforeEach(() => {
    written = [];
    global.ClipboardItem = class {
      constructor(items) { this.items = items; }
    };
    write = jest.fn(async (items) => { written.push(...items); });
    writeText = jest.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { write, writeText }, configurable: true,
    });
    pgAdmin.Browser.notifier.error.mockClear();
  });

  afterEach(() => {
    delete global.ClipboardItem;
  });

  it('starts the write before the text is known, then copies it', async () => {
    let resolveText;
    const result = copyPromisedTextToClipboard(
      new Promise((resolve) => { resolveText = resolve; }));
    // The write has to start whilst the click is still being handled.
    expect(write).toHaveBeenCalledTimes(1);
    resolveText('postgresql://h/d');
    await expect(result).resolves.toBe(true);
    const blob = await written[0].items['text/plain'];
    expect(blob.type).toBe('text/plain');
    expect(await readBlob(blob)).toBe('postgresql://h/d');
    expect(getCopiedText()).toBe('postgresql://h/d');
    expect(pgAdmin.Browser.notifier.error).not.toHaveBeenCalled();
  });

  it('reports failure when the clipboard write is rejected', async () => {
    write.mockRejectedValue(new Error('NotAllowedError'));
    await expect(copyPromisedTextToClipboard(Promise.resolve('t')))
      .resolves.toBe(false);
    expect(pgAdmin.Browser.notifier.error)
      .toHaveBeenCalledWith('Does not have clipboard access');
  });

  it('rejects with the error of the text, copying nothing', async () => {
    await copyText('earlier');
    write.mockImplementation(async (items) => {
      await items[0].items['text/plain'];
    });
    const error = new Error('request failed');
    await expect(copyPromisedTextToClipboard(Promise.reject(error)))
      .rejects.toBe(error);
    expect(getCopiedText()).toBe('earlier');
    expect(pgAdmin.Browser.notifier.error).not.toHaveBeenCalled();
  });

  it('copies the text once known where ClipboardItem is not supported', async () => {
    delete global.ClipboardItem;
    await expect(copyPromisedTextToClipboard(Promise.resolve('t')))
      .resolves.toBe(true);
    expect(writeText).toHaveBeenCalledWith('t');
    expect(write).not.toHaveBeenCalled();
  });
});
