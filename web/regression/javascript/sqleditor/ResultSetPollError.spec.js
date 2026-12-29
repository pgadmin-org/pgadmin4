/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The poll endpoint returns a failed query with HTTP 200 and success set to
// 0, rather than as an HTTP 500 that some proxies rewrite. The Query Tool
// must report it exactly as it reports a rejected poll request. #10615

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

import { ResultSetUtils } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSet';
import { QUERY_TOOL_EVENTS } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolConstants';

describe('ResultSetUtils.pollForResult query errors', () => {
  const errormsg = 'ERROR:  syntax error at or near "SELEC"';
  const errorData = {transaction_status: 3, explain_query_length: 0};
  const flags = {isQueryTool: true, external: false, reconnect: false, executeCursor: true};
  let eventBus, api, rsu;

  beforeEach(() => {
    eventBus = {
      fireEvent: jest.fn(),
      registerListener: jest.fn(),
      deregisterListener: jest.fn(),
    };
    api = {post: jest.fn(), get: jest.fn()};
    rsu = new ResultSetUtils(api, {modal: {}, params: {sid: 1, user: 'postgres'}}, 1234, true);
    rsu.setEventBus(eventBus);
    rsu.setStartTime(new Date());
    rsu.query = 'SELEC 1';
    rsu.historyQuerySource = 'execute';
  });

  const firedWith = (event) => eventBus.fireEvent.mock.calls.filter((c) => c[0] === event);

  const response = (status, data) => ({
    status: status,
    headers: {'content-type': 'application/json'},
    data: data,
  });

  const runPoll = async () => {
    const onResultsAvailable = jest.fn();
    const onPollError = jest.fn();
    await rsu.pollForResult(onResultsAvailable, jest.fn(), onPollError, null, flags);
    return {onResultsAvailable, onPollError};
  };

  const expectQueryErrorReported = ({onResultsAvailable, onPollError}) => {
    expect(onResultsAvailable).not.toHaveBeenCalled();
    expect(onPollError).toHaveBeenCalledTimes(1);

    expect(firedWith(QUERY_TOOL_EVENTS.EXECUTION_END)).toHaveLength(1);
    expect(firedWith(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS)).toEqual([
      [QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, 3],
    ]);
    expect(firedWith(QUERY_TOOL_EVENTS.HIGHLIGHT_ERROR)).toEqual([
      [QUERY_TOOL_EVENTS.HIGHLIGHT_ERROR, {errormsg, data: errorData}, true],
    ]);

    const history = firedWith(QUERY_TOOL_EVENTS.PUSH_HISTORY);
    expect(history).toHaveLength(1);
    expect(history[0][1]).toMatchObject({status: false, query: 'SELEC 1', message: errormsg});

    const apiErrors = firedWith(QUERY_TOOL_EVENTS.HANDLE_API_ERROR);
    expect(apiErrors).toHaveLength(1);
    expect(apiErrors[0][1].response.data.errormsg).toBe(errormsg);
  };

  it('reports a query error returned with HTTP 200 and success 0', async () => {
    api.get.mockResolvedValue(response(200, {success: 0, errormsg, info: '', result: null, data: errorData}));

    expectQueryErrorReported(await runPoll());
    expect(api.get).toHaveBeenCalledTimes(1);
  });

  it('still reports a query error returned with HTTP 500', async () => {
    api.get.mockRejectedValue({
      response: response(500, {success: 0, errormsg, info: '', result: null, data: errorData}),
    });

    expectQueryErrorReported(await runPoll());
  });

  it('does not treat a successful poll as a query error', async () => {
    api.get.mockResolvedValue(response(200, {
      success: 1, errormsg: '', info: '', result: null,
      data: {status: 'Cancel', result: 'Execution Cancelled!'},
    }));

    const {onPollError} = await runPoll();

    expect(onPollError).not.toHaveBeenCalled();
    expect(firedWith(QUERY_TOOL_EVENTS.HANDLE_API_ERROR)).toHaveLength(0);
    expect(firedWith(QUERY_TOOL_EVENTS.TASK_END)).toHaveLength(1);
  });
});
