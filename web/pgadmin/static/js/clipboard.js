/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import pgAdmin from 'sources/pgadmin';

/*
 * pgAdmin keeps its own copy of the last thing copied, so that the Query
 * Tool data grid can paste rows without asking for clipboard read
 * permission, and can use the raw row data to tell NULLs from empty strings.
 *
 * The copy is held in memory only, never in localStorage or sessionStorage,
 * so it does not outlive the browser session or survive on disk for the next
 * user of a shared browser profile. Tabs and windows of the same pgAdmin
 * origin (for example a Query Tool opened in a new browser tab) are kept in
 * step over a BroadcastChannel, and a newly opened tab asks the others for
 * the current value when it loads.
 */
const CHANNEL_NAME = 'pgadmin-clipboard';

/* Keys that older versions of pgAdmin left in localStorage. */
const LEGACY_STORAGE_KEYS = ['clipboard', 'copied-rows', 'copied-with-headers'];

let store = {ts: 0, text: null, extra: null};
let channel = null;

function setStore(newStore) {
  if((newStore?.ts ?? 0) >= store.ts) {
    store = {
      ts: newStore.ts,
      text: newStore.text ?? null,
      extra: newStore.extra ?? null,
    };
  }
}

/*
 * A timestamp for a new update to this tab's own store, guaranteed to be
 * strictly newer than whatever is there now even if the system clock has
 * moved backwards since -- otherwise a clock going backwards would make
 * setStore() silently drop the update (including a clear on logout).
 */
function nextTs() {
  return Math.max(Date.now(), store.ts + 1);
}

function broadcast(message) {
  try {
    channel?.postMessage(message);
  } catch {
    /* Another tab simply won't see the update. */
  }
}

function setupChannel() {
  if(typeof BroadcastChannel === 'undefined') {
    return;
  }
  try {
    channel = new BroadcastChannel(CHANNEL_NAME);
  } catch {
    channel = null;
    return;
  }
  channel.onmessage = (ev)=>{
    const msg = ev?.data;
    if(msg?.type === 'set' || msg?.type === 'clear') {
      setStore(msg.store);
    } else if(msg?.type === 'request' && store.text !== null) {
      broadcast({type: 'set', store: store});
    }
  };
  broadcast({type: 'request'});
}

function removeLegacyStorage() {
  try {
    LEGACY_STORAGE_KEYS.forEach((key)=>localStorage.removeItem(key));
  } catch {
    /* Storage may be unavailable; nothing to remove then. */
  }
}

function storeText(text, persist=true, extra=null) {
  const ts = nextTs();
  const newStore = persist ?
    {ts, text: text, extra: extra} :
    {ts, text: null, extra: null};
  setStore(newStore);
  broadcast({type: persist ? 'set' : 'clear', store: newStore});
}

/*
 * Copy text to the system clipboard. Resolves to whether the text reached
 * the system clipboard. pgAdmin's own copy is updated before the system
 * clipboard write starts, so that a paste whilst the write is pending never
 * reads the previous copy's text.
 *
 * By default pgAdmin's in-memory copy is updated too, so that the data grid
 * can paste it. Pass {persist: false} for secrets such as passwords: the
 * value then goes to the system clipboard only, and pgAdmin's own copy is
 * cleared so that a later paste in the grid does not use stale data.
 * 'extra' carries additional data for the reader (the data grid uses it for
 * the raw rows and the header flag).
 */
export async function copyToClipboard(text, {persist=true, extra=null}={}) {
  storeText(text, persist, extra);
  let copied = true;
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    /* Suppress error */
    pgAdmin.Browser.notifier.error('Does not have clipboard access');
    copied = false;
  }
  return copied;
}

/*
 * Copy text that is not known yet, such as text built from a server
 * response, given a promise of it. Safari only allows a clipboard write made
 * within the user's click, which has ended by the time a request completes,
 * so where the browser supports it the write starts now, with the text to
 * follow. Resolves as copyToClipboard() does, or rejects with the error the
 * text's promise rejected with, in which case nothing is copied.
 */
export async function copyPromisedTextToClipboard(textPromise) {
  if (typeof ClipboardItem === 'undefined' || !navigator.clipboard?.write) {
    return copyToClipboard(await textPromise);
  }
  // The text's own failure is reported from here rather than as the write's.
  textPromise.catch(()=>{/* handled below */});
  let copied = true;
  try {
    await navigator.clipboard.write([new ClipboardItem({
      'text/plain': textPromise.then((text)=>new Blob([text], {type: 'text/plain'})),
    })]);
  } catch {
    copied = false;
  }
  const text = await textPromise;
  if (!copied) {
    pgAdmin.Browser.notifier.error('Does not have clipboard access');
  }
  storeText(text);
  return copied;
}

export function getFromClipboard() {
  return store.text;
}

export function getClipboardExtra() {
  return store.extra;
}

/*
 * Forget pgAdmin's copy of the clipboard in this and every other tab, and
 * remove anything older versions stored in localStorage. Called on logout and
 * when the login page loads.
 */
export function clearClipboard() {
  const newStore = {ts: nextTs(), text: null, extra: null};
  setStore(newStore);
  broadcast({type: 'clear', store: newStore});
  removeLegacyStorage();
}

removeLegacyStorage();
setupChannel();
