/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

jest.unmock('zustand');

/* The main window and a tool tab each load their own copy of the store, and
  talk to each other over a broadcast channel. */
class LinkedChannel {
  static all = [];
  delay = 1;

  constructor() {
    LinkedChannel.all.push(this);
  }

  postMessage(data) {
    LinkedChannel.all.filter((c)=>c !== this).forEach((c)=>c.receive(data));
  }

  // As in a browser, a message arrives later, and after more time in a busy window.
  async receive(data) {
    for(let i=0; i<this.delay; i++) {
      await null;
    }
    this.onmessage?.({data});
  }
}

function loadStore() {
  let store;
  jest.isolateModules(()=>{
    store = require('../../../pgadmin/preferences/static/js/store');
    store.pgAdmin = require('sources/pgadmin').default;
  });
  return store;
}

const theme = (store)=>store.default.getState().getPreferences('misc', 'theme').value;
const themed = (value, version)=>({data: [{module: 'misc', name: 'theme', value}], version});

const flush = async ()=>{
  for(let i=0; i<10; i++) {
    await null;
  }
};

describe('preferences of a tool tab', ()=>{
  const channelMock = global.BroadcastChannel;
  let main, tab;

  beforeEach(()=>{
    jest.useFakeTimers(); // An answer must be enough, without a timer.
    LinkedChannel.all = [];
    global.BroadcastChannel = LinkedChannel;
    main = loadStore();
    tab = loadStore();
    window.pgAdmin = main.pgAdmin; // The window that the tab was opened from.
  });

  afterEach(()=>{
    jest.useRealTimers();
    global.BroadcastChannel = channelMock;
    delete window.pgAdmin;
  });

  it('are ready as soon as the main window answers', async ()=>{
    main.setupPreferenceBroadcast();
    main.default.setState(themed('dark', 10));
    await flush(); // So that the tab gets an answer, not this change.

    await tab.listenPreferenceBroadcast();
    expect(theme(tab)).toBe('dark');
  });

  it('are waited for while the main window is still loading its own', async ()=>{
    const ready = jest.fn();
    main.setupPreferenceBroadcast();
    const listening = tab.listenPreferenceBroadcast().then(ready);
    await flush();
    expect(ready).not.toHaveBeenCalled();

    main.default.setState(themed('dark', 10));
    await listening;
    expect(theme(tab)).toBe('dark');
  });

  it('are those of the window it was opened from, not of another one that answers first', async ()=>{
    const [mainChannel] = LinkedChannel.all;
    const other = loadStore();
    other.setupPreferenceBroadcast();
    other.default.setState(themed('light', 9));
    main.setupPreferenceBroadcast();
    main.default.setState(themed('dark', 10));
    await flush();
    mainChannel.delay = 5;

    expect(await tab.listenPreferenceBroadcast().then(()=>theme(tab))).toBe('dark');
  });

  it('follow later changes, but not older ones', async ()=>{
    main.setupPreferenceBroadcast();
    main.default.setState(themed('dark', 10));
    await tab.listenPreferenceBroadcast();

    main.default.setState(themed('light', 11));
    main.default.setState(themed('dark', 10));
    await flush();
    expect(theme(tab)).toBe('light');
  });
});
