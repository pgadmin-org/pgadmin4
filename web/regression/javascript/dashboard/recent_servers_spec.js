/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import current_user from 'pgadmin.user_management.current_user';
import { getRecentServers, recordRecentServer, MAX_RECENT_SERVERS }
  from '../../../pgadmin/dashboard/static/js/recent_servers';

describe('recent servers', () => {
  const userId = current_user.id;

  afterEach(() => {
    localStorage.clear();
    current_user.id = userId;
  });

  it('keeps the newest first without duplicates', () => {
    recordRecentServer(1);
    recordRecentServer('2');
    recordRecentServer(1);
    expect(getRecentServers()).toEqual([1, 2]);
  });

  it('keeps only the most recent few', () => {
    for (let sid = 1; sid <= MAX_RECENT_SERVERS + 2; sid++) {
      recordRecentServer(sid);
    }
    expect(getRecentServers()).toHaveLength(MAX_RECENT_SERVERS);
    expect(getRecentServers()[0]).toBe(MAX_RECENT_SERVERS + 2);
  });

  it('keeps each user\'s list separate', () => {
    recordRecentServer(1);
    current_user.id = 'another-user';
    expect(getRecentServers()).toEqual([]);
  });

  it('ignores invalid ids and corrupt storage', () => {
    recordRecentServer('not-a-server');
    expect(getRecentServers()).toEqual([]);
    localStorage.setItem(`pgadmin:recentServers:${userId}`, '{oops');
    expect(getRecentServers()).toEqual([]);
  });
});
