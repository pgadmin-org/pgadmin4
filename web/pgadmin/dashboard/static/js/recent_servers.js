/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The servers this user connected to most recently in this browser, newest
// first, for the welcome dashboard. Only server ids are stored; names are
// looked up when the dashboard is shown, so a deleted server just drops out.
import current_user from 'pgadmin.user_management.current_user';

export const MAX_RECENT_SERVERS = 5;

function storageKey() {
  return `pgadmin:recentServers:${current_user.id}`;
}

export function getRecentServers() {
  try {
    const ids = JSON.parse(localStorage.getItem(storageKey()));
    return Array.isArray(ids) ? ids.filter(Number.isInteger) : [];
  } catch {
    return [];
  }
}

export function recordRecentServer(sid) {
  sid = parseInt(sid);
  if (!Number.isInteger(sid)) {
    return;
  }
  const ids = [sid, ...getRecentServers().filter((id) => id !== sid)];
  try {
    localStorage.setItem(storageKey(),
      JSON.stringify(ids.slice(0, MAX_RECENT_SERVERS)));
  } catch {
    /* Storage is full or disabled: the list is a convenience only. */
  }
}
