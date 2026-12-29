/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The Object Explorer uses its own connection, so it must be updated when the
// changes a query made to database objects are committed, not before. #8250

jest.mock('sources/url_for', () => ({
  __esModule: true,
  default: jest.fn((endpoint) => `/mock/${endpoint}`),
}));

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', () => {
  const React = require('react');
  return {
    QueryToolContext: React.createContext(null),
    QueryToolConnectionContext: React.createContext(null),
    QueryToolEventsContext: React.createContext(null),
  };
});

jest.mock('../../../pgadmin/static/js/components/ReactCodeMirror', () => ({
  __esModule: true,
  default: ({ value }) => value,
}));

jest.mock('../../../pgadmin/static/js/components/JsonEditor', () => ({
  __esModule: true,
  default: () => null,
}));

// ResultSet.jsx pulls in the map and chart viewers, which this test never
// renders and whose ESM-only dependencies Jest cannot load.
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GeometryViewer', () => ({
  GeometryViewer: () => null,
}));
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/sections/GraphVisualiser', () => ({
  GraphVisualiser: () => null,
}));

jest.mock('sources/window', () => ({
  __esModule: true,
  default: {pgAdmin: {Browser: {Events: {trigger: jest.fn()}}}},
}));

import pgWindow from 'sources/window';
import { ResultSetUtils } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet';

const IDLE = 0;
const INTRANS = 2;

describe('ResultSetUtils object changes', () => {
  const trigger = pgWindow.pgAdmin.Browser.Events.trigger;
  let api, rsu;

  beforeEach(() => {
    trigger.mockClear();
    api = {post: jest.fn(), get: jest.fn()};
    rsu = new ResultSetUtils(api, {modal: {}, params: {sid: 1, user: 'postgres'}}, 1234, true);
    rsu.setEventBus({fireEvent: jest.fn()});
    rsu.setQtPref({refresh_object_explorer: true});
    rsu.setStartTime(new Date());
  });

  const poll = async (commands, transactionStatus, onResultsAvailable=jest.fn(), onPollError=jest.fn(), committed=null) => {
    api.get.mockResolvedValue({data: {success: 1, data: {
      status: 'Success', result: 'DONE', colinfo: null, transaction_status: transactionStatus,
      object_changes: commands && {sid: 1, did: 5, commands, committed},
    }}});
    await rsu.pollForResult(onResultsAvailable, jest.fn(), onPollError, null, {});
  };

  it('updates the Object Explorer once the query completes', async () => {
    await poll(['CREATE TABLE', 'DROP VIEW'], IDLE);
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['CREATE TABLE', 'DROP VIEW']],
    ]);

    await poll(null, IDLE);
    expect(trigger).toHaveBeenCalledTimes(1);
  });

  it('waits for the transaction to end', async () => {
    await poll(['CREATE TABLE'], INTRANS);
    await poll(['CREATE TABLE', 'CREATE ROLE'], INTRANS);
    await poll(null, INTRANS);
    expect(trigger).not.toHaveBeenCalled();

    await poll(null, IDLE);
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['CREATE TABLE', 'CREATE ROLE']],
    ]);
  });

  it('does not wait for a transaction started after a commit', async () => {
    const pollCommitted = (commands, committed, status) =>
      poll(commands, status, jest.fn(), jest.fn(), committed);

    // BEGIN; CREATE TABLE ...; COMMIT; BEGIN; DROP VIEW ...;
    await pollCommitted(['DROP VIEW'], ['CREATE TABLE'], INTRANS);
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['CREATE TABLE']],
    ]);

    // COMMIT; BEGIN;
    trigger.mockClear();
    await pollCommitted([], [], INTRANS);
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['DROP VIEW']],
    ]);

    // Nothing is left to show once that transaction ends.
    trigger.mockClear();
    await pollCommitted([], [], IDLE);
    expect(trigger).not.toHaveBeenCalled();

    // BEGIN; CREATE TABLE ...; COMMIT; CREATE ROLE ...;
    await pollCommitted(['CREATE ROLE'], ['CREATE TABLE'], IDLE);
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['CREATE TABLE', 'CREATE ROLE']],
    ]);
  });

  it('updates the Object Explorer when saving data commits the transaction', async () => {
    await poll(['CREATE TABLE'], INTRANS);
    rsu.refreshObjectExplorer(null, INTRANS);
    expect(trigger).not.toHaveBeenCalled();

    rsu.refreshObjectExplorer(null, IDLE);
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['CREATE TABLE']],
    ]);
  });

  it('forgets the changes of a transaction when the connection is changed', async () => {
    await poll(['CREATE TABLE'], INTRANS);
    rsu.setTransId(1234);
    rsu.setTransId(5678);
    await poll(['CREATE ROLE'], IDLE);
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['CREATE ROLE']],
    ]);
  });

  it('forgets pending changes when reconnecting with the same transaction id', async () => {
    await poll(['CREATE TABLE'], INTRANS);
    expect(rsu.objectChanges).not.toBeNull();

    api.post.mockResolvedValue({data: {data: {status: true}}});
    await rsu.startExecution('SELECT 1', null, '', jest.fn(), {isQueryTool: true, reconnect: true});
    expect(rsu.objectChanges).toBeNull();

    await poll(null, IDLE);
    expect(trigger).not.toHaveBeenCalled();
  });

  it('forgets pending changes and ignores stale polls after a lost connection with the same transaction id', async () => {
    await poll(['CREATE TABLE'], INTRANS);
    let pollStarted, resolveStale;
    const started = new Promise((resolve) => { pollStarted = resolve; });
    api.get.mockImplementationOnce(() => {
      pollStarted();
      return new Promise((resolve) => { resolveStale = resolve; });
    });
    const stalePoll = rsu.pollForResult(jest.fn(), jest.fn(), jest.fn(), null, {});
    await started;

    rsu.handlePollError({response: {
      status: 503,
      headers: {'content-type': 'application/json'},
      data: {info: 'CONNECTION_LOST', errormsg: 'Connection lost'},
    }}, null, {});
    expect(rsu.objectChanges).toBeNull();

    resolveStale({data: {success: 1, data: {
      status: 'Success', result: 'DONE', colinfo: null, transaction_status: IDLE,
      object_changes: {sid: 1, did: 5, commands: ['CREATE TABLE'], committed: null},
    }}});
    await stalePoll;
    expect(rsu.objectChanges).toBeNull();
    expect(trigger).not.toHaveBeenCalled();
  });

  it('ignores object changes from a stale poll after the connection is changed', async () => {
    let pollStarted, resolveStale;
    const started = new Promise((resolve) => { pollStarted = resolve; });
    api.get.mockImplementationOnce(() => {
      pollStarted();
      return new Promise((resolve) => {
        resolveStale = resolve;
      });
    });
    const stalePoll = rsu.pollForResult(jest.fn(), jest.fn(), jest.fn(), null, {});
    await started;

    rsu.setTransId(5678);
    resolveStale({data: {success: 1, data: {
      status: 'Success', result: 'DONE', colinfo: null, transaction_status: INTRANS,
      object_changes: {sid: 1, did: 5, commands: ['CREATE TABLE'], committed: null},
    }}});
    await stalePoll;
    expect(rsu.objectChanges).toBeNull();
    expect(trigger).not.toHaveBeenCalled();

    // A later idle poll on the new connection must not flush the stale change.
    await poll(null, IDLE);
    expect(trigger).not.toHaveBeenCalled();
  });

  it('ignores object changes from a stale failed poll after the connection is changed', async () => {
    let pollStarted, resolveStale;
    const started = new Promise((resolve) => { pollStarted = resolve; });
    api.get.mockImplementationOnce(() => {
      pollStarted();
      return new Promise((resolve) => {
        resolveStale = resolve;
      });
    });
    const stalePoll = rsu.pollForResult(jest.fn(), jest.fn(), jest.fn(), null, {});
    await started;

    rsu.setTransId(5678);
    resolveStale({headers: {'content-type': 'application/json'}, data: {
      success: 0, errormsg: 'ERROR: division by zero', data: {
        transaction_status: IDLE,
        object_changes: {sid: 1, did: 5, commands: ['CREATE TABLE'], committed: null},
      },
    }});
    await stalePoll;
    expect(rsu.objectChanges).toBeNull();
    expect(trigger).not.toHaveBeenCalled();
  });

  it('updates the Object Explorer when a later statement fails', async () => {
    api.get.mockResolvedValue({headers: {'content-type': 'application/json'}, data: {success: 0, errormsg: 'ERROR: division by zero', data: {
      transaction_status: IDLE, object_changes: {sid: 1, did: 5, commands: ['CREATE TABLE']},
    }}});
    await rsu.pollForResult(jest.fn(), jest.fn(), jest.fn(), null, {});
    expect(trigger.mock.calls).toEqual([
      ['pgadmin:browser:tree:sync', 1, 5, ['CREATE TABLE']],
    ]);
  });

  it('shows the result even if the main window can not be accessed', async () => {
    const warn = jest.spyOn(console, 'warn').mockImplementation(() => {});
    const onResultsAvailable = jest.fn();
    const onPollError = jest.fn();
    trigger.mockImplementationOnce(() => { throw new Error('SecurityError'); });
    await poll(['CREATE TABLE'], IDLE, onResultsAvailable, onPollError);
    expect(onResultsAvailable).toHaveBeenCalledTimes(1);
    expect(trigger).toHaveBeenCalledTimes(1);
    expect(onResultsAvailable.mock.invocationCallOrder[0])
      .toBeLessThan(trigger.mock.invocationCallOrder[0]);
    expect(onPollError).not.toHaveBeenCalled();
    warn.mockRestore();
  });

  it('does nothing when no objects were changed', async () => {
    await poll(null, IDLE);
    expect(trigger).not.toHaveBeenCalled();
  });

  it('does nothing and keeps no pending changes when the preference is off', async () => {
    rsu.setQtPref({refresh_object_explorer: false});
    await poll(['CREATE TABLE'], INTRANS);
    expect(rsu.objectChanges).toBeNull();
    await poll(['CREATE TABLE'], IDLE);
    expect(trigger).not.toHaveBeenCalled();

    // Turning the preference on later must not flush anything from while it was off.
    rsu.setQtPref({refresh_object_explorer: true});
    await poll(null, IDLE);
    expect(trigger).not.toHaveBeenCalled();
  });
});
