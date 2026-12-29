/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import _ from 'lodash';
import { styled } from '@mui/material/styles';
import React, { useContext, useEffect, useRef, useState }  from 'react';
import QueryToolDataGrid, { GRID_ROW_SELECT_KEY } from '../QueryToolDataGrid';
import {CONNECTION_STATUS, PANELS, QUERY_TOOL_EVENTS, MODAL_DIALOGS, DEFAULT_RESULT_DOWNLOAD_FORMAT} from '../QueryToolConstants';
import url_for from 'sources/url_for';
import getApiInstance, { parseApiError } from '../../../../../../static/js/api_instance';
import { QueryToolContext, QueryToolEventsContext } from '../QueryToolComponent';
import gettext from 'sources/gettext';
import Loader from 'sources/components/Loader';
import { Box } from '@mui/material';
import { ResultSetToolbar } from './ResultSetToolbar';
import { LayoutDockerContext } from '../../../../../../static/js/helpers/Layout';
import { GeometryViewer } from './GeometryViewer';
import Explain from '../../../../../../static/js/Explain';
import { QuerySources } from './QueryHistory';
import DownloadUtils from '../../../../../../static/js/DownloadUtils';
import CopyData from '../QueryToolDataGrid/CopyData';
import moment from 'moment';
import ConfirmSaveContent from '../../../../../../static/js/Dialogs/ConfirmSaveContent';
import EmptyPanelMessage from '../../../../../../static/js/components/EmptyPanelMessage';
import { GraphVisualiser } from './GraphVisualiser';
import { RecordView } from './RecordView';
import { usePgAdmin } from '../../../../../../static/js/PgAdminProvider';
import pgAdmin from 'sources/pgadmin';
import pgWindow from 'sources/window';
import { connectServer, connectServerModal } from '../connectServer';
import { useLatestFunc } from '../../../../../../static/js/custom_hooks';
import { getClipboardExtra } from '../../../../../../static/js/clipboard';

const StyledBox = styled('div')(({theme}) => ({
  display: 'flex',
  height: '100%',
  flexDirection: 'column',
  backgroundColor: theme.otherVars.qtDatagridBg,
}));

export class ResultSetUtils {
  constructor(api, queryToolCtx, transId, isQueryTool=true) {
    this.api = api;
    this.transId = transId;
    this.startTime = new Date();
    this.clientPK = null;
    this.isQueryTool = isQueryTool;
    this.clientPKLastIndex = 0;
    this.historyQuerySource = null;
    this.hasQueryCommitted = false;
    this.queryToolCtx = queryToolCtx;
    this.setLoaderText = null;
    /* Counts executions, so a fetch can tell whether its result was replaced */
    this.executionCount = 0;
    /* Changes to database objects the Object Explorer does not show yet */
    this.objectChanges = null;
    /* Incremented whenever the underlying connection is replaced or lost */
    this.connectionGen = 0;
  }

  resetObjectChanges() {
    this.objectChanges = null;
    this.connectionGen++;
  }

  setTransId(transId) {
    /* It changes along with the connection, and what was not committed on the
     * previous one is lost. */
    if(transId != this.transId) {
      this.resetObjectChanges();
    }
    this.transId = transId;
  }

  static generateURLReconnectionFlag(baseUrl, transId, shouldReconnect) {
    let url = url_for(baseUrl, {
      'trans_id': transId,
    });

    if (shouldReconnect) {
      url += '?connect=1';
    }
    return url;
  }

  static prepareAnalyzeSql(sqlStatement, analyzeSql) {
    return {
      sql: sqlStatement,
      explain_plan: analyzeSql,
    };
  }

  static wasConnectionLostToPythonServer(httpResponse) {
    return _.isUndefined(httpResponse) || _.isUndefined(httpResponse.data);
  }

  static wasDatabaseConnectionLost(httpMessage) {
    return httpMessage.response.status === 503 &&
      httpMessage.response.data.info !== undefined &&
      httpMessage.response.data.info === 'CONNECTION_LOST';
  }

  static isCryptKeyMissing(httpMessage) {
    return httpMessage.response.status === 503 &&
      httpMessage.response.data.info !== undefined &&
      httpMessage.response.data.info === 'CRYPTKEY_MISSING';
  }

  static isSqlCorrect(httpMessageData) {
    return httpMessageData.data.status;
  }

  static extractErrorMessage(httpMessage) {
    let msg = httpMessage.errormsg;
    if (httpMessage.responseJSON?.errormsg !== undefined)
      msg = httpMessage.responseJSON.errormsg;

    return msg;
  }

  static isQueryFinished(httpMessage) {
    return httpMessage.data.data.status === 'Success';
  }

  static isQueryStillRunning(httpMessage) {
    return httpMessage.data.data.status === 'Busy';
  }

  static isQueryCancelled(httpMessage) {
    return httpMessage.data.data.status === 'Cancel';
  }

  static isQueryFailed(httpMessage) {
    /* A query error is returned with HTTP 200 and success set to 0 */
    return httpMessage.data.success === 0;
  }

  static isConnectionToServerLostWhilePolling(httpMessage) {
    return httpMessage.data.data.status === 'NotConnected';
  }

  setStartTime(start) {
    this.startTime = start;
  }

  setEndTime(end) {
    this.endTime = end;
  }

  queryRunTime() {
    let total_ms = moment(this.endTime).diff(this.startTime);
    let result = '';
    let secs, mins, hrs;

    /* Extract seconds from millisecs */
    secs = parseInt(total_ms/1000);
    total_ms = total_ms%1000;

    /* Extract mins from seconds */
    mins = parseInt(secs/60);
    secs = secs%60;

    /* Extract hrs from mins */
    hrs = parseInt(mins/60);
    mins = mins%60;

    result = (hrs>0 ? hrs + ' ' + gettext('hr') + ' ': '')
            + (mins>0 ? mins + ' ' + gettext('min') + ' ': '')
            + (hrs<=0 && secs>0 ? secs + ' ' + gettext('secs') + ' ': '')
            + (hrs<=0 && mins<=0 ? total_ms + ' ' + gettext('msec') + ' ':'');
    return result.trim();
  }

  setEventBus(eventBus) {
    this.eventBus = eventBus;
  }

  setQtPref(pref) {
    this.qtPref = pref;
  }

  setStartData(data) {
    this.startData = data;
  }

  resetClientPKIndex() {
    this.clientPKLastIndex = 0;
  }

  setClientPK(clientPK) {
    this.clientPK = clientPK || GRID_ROW_SELECT_KEY;
  }

  hasResultsToDisplay(res) {
    return res.colinfo != null;
  }

  isAtBottom({ currentTarget }) {
    return currentTarget.scrollTop + 10 >= currentTarget.scrollHeight - currentTarget.clientHeight;
  }

  postExecutionApi(query, explainObject, isQueryTool=true, reconnect=false) {
    if(isQueryTool) {
      return this.api.post(
        ResultSetUtils.generateURLReconnectionFlag('sqleditor.query_tool_start', this.transId, reconnect),
        JSON.stringify({
          sql: query,
          explain_plan: explainObject,
        })
      );
    } else {
      return this.api.get(
        ResultSetUtils.generateURLReconnectionFlag('sqleditor.view_data_start', this.transId, reconnect)
      );
    }
  }

  async startExecution(query, explainObject, macroSQL, onIncorrectSQL, flags={
    isQueryTool: true, external: false, reconnect: false, executeCursor: false, refreshData: false,
  }) {
    this.executionCount++;
    let startTime = new Date();
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, '');
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TASK_START,
      flags.refreshData ? gettext('Refetching latest results...') : gettext('Waiting for the query to complete...'),
      startTime
    );
    this.setStartTime(startTime);
    this.query = query;
    this.historyQuerySource = flags.isQueryTool ? QuerySources.EXECUTE : QuerySources.VIEW_DATA;
    if(flags.refreshData) {
      this.historyQuerySource = null;
    } else if(explainObject) {
      if(explainObject.analyze) {
        this.historyQuerySource = QuerySources.EXPLAIN_ANALYZE;
      } else {
        this.historyQuerySource = QuerySources.EXPLAIN;
      }
    } else if(query == 'COMMIT;') {
      this.historyQuerySource = QuerySources.COMMIT;
    } else if(query == 'ROLLBACK;') {
      this.historyQuerySource = QuerySources.ROLLBACK;
    }
    if (flags.reconnect) {
      this.resetObjectChanges();
    }
    try {
      let {data: httpMessageData} = await this.postExecutionApi(query, explainObject, flags.isQueryTool, flags.reconnect);

      if (ResultSetUtils.isSqlCorrect(httpMessageData)) {
        this.setStartData(httpMessageData.data);
        if(!flags.isQueryTool) {
          this.query = httpMessageData.data.sql;
          this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_FILTER_INFO, httpMessageData.data.can_filter, httpMessageData.data.filter_applied);
          this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_LIMIT_VALUE, httpMessageData.data.limit);
          this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, httpMessageData.data.sql, false);
        }
        if(httpMessageData.data.notifies) {
          this.eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_NOTICE, httpMessageData.data.notifies);
        }
        return true;
      } else {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, httpMessageData.data.result);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.MESSAGES);
        onIncorrectSQL();
        this.resetClientPKIndex();
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_HISTORY, {
          status: false,
          start_time: this.startTime,
          query: this.query,
          row_affected: null,
          total_time: null,
          message: httpMessageData.data.result,
          query_source: this.historyQuerySource,
          is_pgadmin_query: false,
        });
        if(!flags.external) {
          this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HIGHLIGHT_ERROR, httpMessageData.data.result, flags.executeCursor);
        }
      }
    } catch(e) {
      if (e?.response?.status == 428 || e?.response?.data?.info == 'CRYPTKEY_MISSING' ||
          e?.response?.data?.info == 'DATAGRID_TRANSACTION_REQUIRED' ||
          (e?.response?.status === 503 && e?.response?.data?.info === 'CONNECTION_LOST')) {
        this.resetObjectChanges();
      }
      /* After reconnecting, re-initialise the transaction and re-run the
       * query. REINIT_QT_CONNECTION is handled by initializeQueryTool(password,
       * explainObject, macroSQL, executeCursor, executeServerCursor, reexecute):
       * executeServerCursor only resets the status bar's server cursor text
       * (queryFinished sets it again if the re-run uses one), so it is false,
       * and reexecute must be true or the Query Tool does not re-run. #10603
       * The re-run rebuilds the query from the editor (or from macroSQL), so
       * an external query without a macro, such as the toolbar's COMMIT or
       * ROLLBACK, is not re-run: the editor's contents would run instead. */
      const reexecute = !(flags.external && _.isEmpty(macroSQL));
      if(e?.response?.status == 428){
        connectServerModal(this.queryToolCtx.modal, e.response?.data?.result, async (passwordData)=>{
          await connectServer(this.api, this.queryToolCtx.modal, this.queryToolCtx.params.sid, this.queryToolCtx.params.user, passwordData, async ()=>{
            await this.eventBus.fireEvent(QUERY_TOOL_EVENTS.REINIT_QT_CONNECTION, '', explainObject, macroSQL, flags.executeCursor, false, reexecute);
          });
        }, ()=>{
          /*This is intentional (SonarQube)*/
        });
      }else if (e?.response?.data.info == 'CRYPTKEY_MISSING'){
        let pgBrowser = window.pgAdmin.Browser;
        pgBrowser.set_master_password('', async (passwordData)=>{
          await connectServer(this.api, this.queryToolCtx.modal, this.queryToolCtx.params.sid, this.queryToolCtx.params.user, passwordData, async ()=>{
            await this.eventBus.fireEvent(QUERY_TOOL_EVENTS.REINIT_QT_CONNECTION, '', explainObject, macroSQL, flags.executeCursor, false, reexecute);
          });
        }, ()=> {
          /*This is intentional (SonarQube)*/
        });
        return;
      }else {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR,
          e,
          {
            connectionLostCallback: ()=>{
              this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, query, {explainObject, external: flags.external, reconnect: true, executeCursor: flags.executeCursor});
            },
            checkTransaction: true,
          }
        );
      }
    }
    return false;
  }

  poll(transId=this.transId) {
    let delay = 1;
    let seconds = parseInt((Date.now() - this.startTime.getTime()) / 1000);
    // calculate & return fall back polling timeout
    if (seconds >= 10 && seconds < 30) {
      delay = 500;
    } else if (seconds >= 30 && seconds < 60) {
      delay = 1000;
    } else if (seconds >= 60 && seconds < 90) {
      delay = 2000;
    } else if (seconds >= 90) {
      delay = 5000;
    } else {
      delay = 1;
    }

    return new Promise((resolve)=>{
      setTimeout(() => {
        resolve(this.api.get(
          url_for('sqleditor.poll', {
            'trans_id': transId,
          })
        ));
      }, delay);
    });
  }

  handlePollError(error, explainObject, flags) {
    const errInfo = error?.response?.data?.info;
    if ((error?.response?.status === 503 && errInfo === 'CONNECTION_LOST') ||
        errInfo === 'DATAGRID_TRANSACTION_REQUIRED' ||
        error?.response?.status === 428) {
      this.resetObjectChanges();
    }
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.MESSAGES);
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, error.response.data.data?.transaction_status);
    if (!flags.external) {
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HIGHLIGHT_ERROR, parseApiError(error, true), flags.executeCursor);
    }
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_HISTORY, {
      status: false,
      start_time: this.startTime,
      query: this.query,
      row_affected: null,
      total_time: this.queryRunTime(),
      message: parseApiError(error, false),
      query_source: this.historyQuerySource,
      is_pgadmin_query: false,
    });
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error, {
      connectionLostCallback: ()=>{
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, this.query, {explainObject, external: flags.external, reconnect: true, executeCursor: flags.executeCursor});
      },
      checkTransaction: true,
    });
  }

  async pollForResult(onResultsAvailable, onExplain, onPollError, explainObject, flags, transId=this.transId, connectionGen=this.connectionGen) {
    try {
      let httpMessage = await this.poll(transId);
      let msg = '';
      if (ResultSetUtils.isQueryFailed(httpMessage)) {
        onPollError();
        this.handlePollError({response: httpMessage}, explainObject, flags);
        /* Statements before the one that failed may have been committed */
        if (transId == this.transId && connectionGen == this.connectionGen) {
          this.refreshObjectExplorer(httpMessage.data.data?.object_changes, httpMessage.data.data?.transaction_status);
        }
        return;
      }
      if(httpMessage.data.data.notifies) {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_NOTICE, httpMessage.data.data.notifies);
      }

      if (ResultSetUtils.isQueryFinished(httpMessage)) {
        this.setEndTime(new Date());
        msg = this.queryFinished(httpMessage, onResultsAvailable, onExplain, transId, connectionGen);
      } else if (ResultSetUtils.isQueryStillRunning(httpMessage)) {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, httpMessage.data.data.transaction_status);
        if(httpMessage.data.data.result) {
          this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, httpMessage.data.data.result, true);
        }
        return Promise.resolve(this.pollForResult(onResultsAvailable, onExplain, onPollError, explainObject, flags, transId, connectionGen));
      } else if (ResultSetUtils.isConnectionToServerLostWhilePolling(httpMessage)) {
        this.resetObjectChanges();
        this.setEndTime(new Date());
        msg = httpMessage.data.data.result;
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, msg, true);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TASK_END, gettext('Connection Error'), this.endTime);
      } else if (ResultSetUtils.isQueryCancelled(httpMessage)) {
        this.setEndTime(new Date());
        msg = httpMessage.data.data.result || gettext('Execution Cancelled!');
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, httpMessage.data.data.result || gettext('Execution Cancelled!'), true);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TASK_END, gettext('Execution Cancelled'), this.endTime);
      }
      if(this.qtPref?.query_success_notification) {
        pgAdmin.Browser.notifier.success(msg);
      }
      if(!ResultSetUtils.isQueryStillRunning(httpMessage) && this.historyQuerySource) {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_HISTORY, {
          status: true,
          start_time: this.startTime,
          query: this.query,
          row_affected: httpMessage.data.data?.rows_affected,
          total_time: this.queryRunTime(),
          message: msg,
          query_source: this.historyQuerySource,
          is_pgadmin_query: false,
        });
      }
    } catch (error) {
      onPollError();
      this.handlePollError(error, explainObject, flags);
    }
  }

  async getWindowRows(fromRownum, toRownum) {
    let url = url_for('sqleditor.fetch_window', {
      'trans_id': this.transId,
      'from_rownum': fromRownum,
      'to_rownum': toRownum,
    });
    const executionCount = this.executionCount;
    const res = await this.api.get(url);
    /* Another query ran whilst fetching, so these rows are no longer shown */
    if(executionCount != this.executionCount) {
      return null;
    }
    /* A failed fetch still returns HTTP 200, with the error in the result */
    if(res.data?.data?.status != 'Success') {
      throw new Error(res.data?.data?.result || gettext('Failed to fetch rows.'));
    }
    return res;
  }

  stopExecution() {
    return this.api.post(
      url_for('sqleditor.cancel_transaction', {'trans_id': this.transId})
    );
  }

  saveData(reqData, shouldReconnect) {
    // Generate the URL with the optional `connect=1` parameter.
    const url = ResultSetUtils.generateURLReconnectionFlag('sqleditor.save', this.transId, shouldReconnect);

    return this.api.post(
      url,
      JSON.stringify(reqData)
    ).then((response) => {
      if (response.data?.data?.status) {
        // Set the commit flag to true if the save was successful
        this.hasQueryCommitted = true;
      }
      return response;
    })
      .catch(async (error) => {
        if (error.response?.status === 428) {
          // Handle 428: Show password dialog.
          return new Promise((resolve, reject) => {
            connectServerModal(
              this.queryToolCtx.modal,
              error.response?.data?.result,
              async (formData) => {
                try {
                  await connectServer(
                    this.api,
                    this.queryToolCtx.modal,
                    this.queryToolCtx.params.sid,
                    this.queryToolCtx.params.user,
                    formData,
                    async () => {
                      let retryRespData = await this.saveData(reqData);
                      // Set the commit flag to true if the save was successful
                      this.hasQueryCommitted = true;
                      pgAdmin.Browser.notifier.success(gettext('Server Connected.'));
                      resolve(retryRespData);
                    }
                  );

                } catch (retryError) {
                  reject(retryError);
                }
              },
              () => this.setLoaderText(null)
            );
          });
        } else if (error.response?.status === 503) {
          // Handle 503: Fire HANDLE_API_ERROR and wait for connectionLostCallback.
          return new Promise((resolve, reject) => {
            this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error, {
              connectionLostCallback: async () => {
                try {
                  // Retry saveData with connect=1
                  let retryRespData = await this.saveData(reqData, true);
                  resolve(retryRespData);
                } catch (retryError) {
                  reject(retryError);
                }
              },
              checkTransaction: true,
              cancelCallback: () => this.setLoaderText(null)
            },
            );
          });
        } else {
          // Set the commit flag to false if there was an error
          this.hasQueryCommitted = false;
          throw error;
        }
      });
  }

  async saveResultsToFile(fileName, onProgress, dataFormat=DEFAULT_RESULT_DOWNLOAD_FORMAT) {
    const mimeTypes = {csv: 'text/csv', json: 'application/json', xml: 'application/xml'};
    try {
      await DownloadUtils.downloadFileStream({
        url: url_for('sqleditor.query_tool_download', {
          'trans_id': this.transId,
        }),
        options: {
          method: 'POST',
          body: JSON.stringify({filename: fileName, query_commited: this.hasQueryCommitted, format: dataFormat})
        }}, fileName, mimeTypes[dataFormat] ?? 'text/csv', onProgress);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS_END);
    } catch (error) {
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS_END);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error);
    }
  }

  async saveBinaryResultsToFile(fileName, rowPos, colPos, onProgress) {
    try {
      await DownloadUtils.downloadFileStream({
        url: url_for('sqleditor.download_binary_data', {
          'trans_id': this.transId,
        }),
        options: {
          method: 'POST',
          body: JSON.stringify({filename: fileName, rowpos: rowPos, colpos: colPos})
        }}, fileName, 'application/octet-stream', onProgress);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS_END);
    } catch (error) {
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS_END);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error);
    }
  }

  includeFilter(reqData) {
    return this.api.post(
      url_for('sqleditor.inclusive_filter', {
        'trans_id': this.transId,
      }),
      JSON.stringify(reqData)
    );
  }

  excludeFilter(reqData) {
    return this.api.post(
      url_for('sqleditor.exclusive_filter', {
        'trans_id': this.transId,
      }),
      JSON.stringify(reqData)
    );
  }

  removeFilter() {
    return this.api.post(
      url_for('sqleditor.remove_filter', {
        'trans_id': this.transId,
      })
    );
  }

  setLimit(limit) {
    return this.api.post(
      url_for('sqleditor.set_limit', {
        'trans_id': this.transId,
      }), JSON.stringify(parseInt(limit))
    );
  }

  // Returns the table column comments of the result set columns, keyed by
  // column key. Computed columns have no table OID and get no comment.
  async getColumnComments(columns) {
    const tableOids = _.uniq(_.compact(columns.map((c)=>c.table_oid)));
    // No prototype, as a column can have any name, even __proto__.
    const comments = Object.create(null);
    if(tableOids.length == 0) {
      return comments;
    }
    const res = await this.api.post(
      url_for('sqleditor.column_comments', {
        'trans_id': this.transId,
      }), JSON.stringify({table_oids: tableOids})
    );
    const byTableColumn = {};
    res.data.data.forEach((r)=>{
      byTableColumn[`${r.table_oid}:${r.table_column}`] = r.description;
    });
    columns.forEach((c)=>{
      const comment = byTableColumn[`${c.table_oid}:${c.table_column}`];
      if(comment) {
        comments[c.key] = comment;
      }
    });
    return comments;
  }

  getFinalColumn(c, isEditable, isPK, pgTypesOidMap) {
    let columnTypeInternal = pgTypesOidMap[c.type_code] || 'unknown';
    let columnType = (isPK ? '[PK] ' : '') + columnTypeInternal;
    let cellType;

    if (c.precision && c.precision >= 0 && c.precision != 65535) {
      columnType += ' (' + c.precision;
      columnType += c.scale && c.scale != 65535 ?
        ',' + c.scale + ')' :
        ')';
    }
    // Identify cell type of column.
    switch (columnTypeInternal) {
    case 'oid':
      cellType = 'oid';
      break;
    case 'json':
    case 'jsonb':
      cellType = 'Json';
      break;
    case 'json[]':
    case 'jsonb[]':
      // These arrive as PostgreSQL array literals such as {"{\"a\": 1}"},
      // which are not valid JSON, so edit them as text like every other
      // array type rather than in the JSON editor (#9094).
      cellType = 'string';
      break;
    case 'smallint':
    case 'smallint[]':
    case 'integer':
    case 'integer[]':
    case 'bigint':
    case 'bigint[]':
    case 'decimal':
    case 'decimal[]':
    case 'numeric':
    case 'numeric[]':
    case 'real':
    case 'real[]':
    case 'double precision':
    case 'double precision[]':
      cellType = 'number';
      break;
    case 'boolean':
      cellType = 'boolean';
      break;
    case 'character':
    case 'character[]':
    case '"char"':
    case '"char"[]':
    case 'character varying':
    case 'character varying[]':
      if (c.display_size && c.display_size >= 0 && c.display_size != 65535) {
        // Update column type to display length on column header
        columnType += ' (' + c.display_size + ')';
      }
      cellType = 'string';
      break;
    case 'bytea':
    case 'bytea[]':
      cellType = 'binary';
      break;
    case 'geometry':
      // PostGIS geometry type
      cellType = 'geometry';
      isEditable = false;
      break;
    case 'geography':
      // PostGIS geography type
      cellType = 'geography';
      isEditable = false;
      break;
    default:
      cellType = 'string';
    }

    let arrayBracketIdx = columnTypeInternal.lastIndexOf('[]');
    return {
      'key': c.name,
      'name': c.name,
      'display_name': c.display_name,
      'type': columnTypeInternal,
      'display_type': columnType,
      'column_type_internal': columnTypeInternal,
      'pos': c.pos,
      'cell': cellType,
      // Generated columns are computed by the server and can't be written.
      'can_edit': (c.name == 'oid' || c.is_generated) ? false : isEditable,
      'not_null': c.not_null,
      'has_default_val': c.has_default_val,
      'is_array': arrayBracketIdx > -1 && arrayBracketIdx + 2 == columnTypeInternal.length,
      'seqtypid': c.seqtypid,
      'isPK': isPK,
      'table_oid': c.table_oid,
      'table_column': c.table_column,
    };
  }

  processColumns(data) {
    let columns = [];
    let self = this;

    let pgTypesOidMap = {};
    _.isArray(data.types) && data.types?.forEach((t)=>{
      pgTypesOidMap[t.oid] = t.typname;
    });

    // Create columns
    data.colinfo.forEach(function(c) {
      let isPK = false,
        isEditable = data.can_edit && (!self.isQueryTool || c.is_editable);

      // Check whether this column is a primary key
      if (isEditable) {
        isPK = _.some(data.primary_keys||[], (_v, key)=>key === c.name);
      }

      // Create column label and type.
      columns.push(self.getFinalColumn(c, isEditable, isPK, pgTypesOidMap));
    });

    return columns;
  }

  processClipboardVal(columnVal, col, rawCopiedVal, pasteSerials) {
    if(columnVal === '' ) {
      if(col.has_default_val) {
        // if column has default value
        columnVal = undefined;
      } else if(rawCopiedVal === null) {
        columnVal = null;
      }
    } else if (col.has_default_val && col.seqtypid && !pasteSerials) {
      // if column has default value and is serial type
      columnVal = undefined;
    }

    if(col.cell === 'boolean') {
      if(columnVal == 'true') {
        columnVal = true;
      } else if(columnVal == 'false') {
        columnVal = false;
      } else if(col.has_default_val) {
        columnVal = undefined;
      } else {
        columnVal = null;
      }
    }
    return columnVal;
  }

  processRows(result, columns, options={}) {
    let retVal = [];
    let {fromClipboard=false, pasteSerials=false, isNewRow=false} = options;
    if(!_.isArray(result) || !_.size(result)) {
      return retVal;
    }
    let copiedRowsObjects = [];
    if(fromClipboard) {
      try {
        /* If the raw row objects are available, use to them identify null values.
         * There are none before the first copy or after a Markdown copy. */
        copiedRowsObjects = JSON.parse(getClipboardExtra()?.rows ?? '[]');
      } catch {/* Suppress the error */}
    }
    for(const [recIdx, rec] of result?.entries()??[]) {
      // Convert 2darray to dict.
      let rowObj = {};
      for(const col of columns) {
        // if column data is not present for existing rows then use null
        // for new rows, it should be undefined if there is default value.
        let columnVal = rec[col.pos] ?? ((col.has_default_val && isNewRow) ? undefined : null);
        /* If the source is clipboard, then it needs some extra handling */
        if(fromClipboard) {
          columnVal = this.processClipboardVal(columnVal, col, copiedRowsObjects[recIdx]?.[col.key], pasteSerials);
        }
        rowObj[col.key] = columnVal;
      }
      /* This will used for uniquely identifying selected rows */
      rowObj[this.clientPK] = this.clientPKLastIndex.toString();
      retVal.push(rowObj);
      this.clientPKLastIndex++;
    }
    return retVal;
  }

  getPlanJson(result, data) {
    if(result && !_.isEmpty(data.colinfo)
      && data.colinfo[0].name == 'QUERY PLAN' && !_.isEmpty(data.types)
      && data.types[0] && data.types[0].typname === 'json') {
      /* json is sent as text, parse it */
      let planJson = JSON.parse(data.result[0][0]);
      if (planJson?.[0]?.hasOwnProperty('Plan') &&
            _.isObject(planJson[0]['Plan'])
      ) {
        return planJson;
      }
    }
    return null;
  }

  /* Until the transaction which changed the objects ends, the changes can't
   * be seen by the connection the Object Explorer uses. */
  refreshObjectExplorer(changes, transactionStatus) {
    if(!this.qtPref?.refresh_object_explorer) {
      this.objectChanges = null;
      return;
    }
    const {sid, did} = changes ?? this.objectChanges ?? {};
    let pending = this.objectChanges?.commands ?? [];
    let commands = [];
    /* A commit also ends the transaction that earlier queries were part of,
     * even if another one was started after it. */
    if(changes?.committed) {
      commands = _.union(pending, changes.committed);
      pending = [];
    }
    pending = _.union(pending, changes?.commands);
    if(transactionStatus == CONNECTION_STATUS.TRANSACTION_STATUS_IDLE) {
      commands = _.union(commands, pending);
      pending = [];
    }
    this.objectChanges = pending.length ? {sid, did, commands: pending} : null;
    if(commands.length) {
      try {
        pgWindow.pgAdmin?.Browser?.Events?.trigger('pgadmin:browser:tree:sync', sid, did, commands);
      } catch(e) {
        /* The main window can't be accessed once it shows another site */
        console.warn(e);
      }
    }
  }

  queryFinished(httpMessage, onResultsAvailable, onExplain, transId=this.transId, connectionGen=this.connectionGen) {
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END, true);
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, httpMessage.data.data.transaction_status);
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TASK_END, gettext('Query complete'), this.endTime);

    let retMsg, tabMsg;
    retMsg = tabMsg = gettext('Query returned successfully in %s.', this.queryRunTime());

    if (httpMessage.data.data?.server_cursor) {
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SERVER_CURSOR, httpMessage.data.data?.server_cursor);
    }
    if(this.hasResultsToDisplay(httpMessage.data.data)) {
      let msg1 = gettext('Successfully run. Total query runtime: %s.', this.queryRunTime());
      let msg2 = gettext('%s rows affected.', httpMessage.data.data?.rows_affected);
      retMsg = msg1 + ' ' + msg2;
      tabMsg = msg1 + '\n' + msg2;
      if(!_.isNull(httpMessage.data.data.additional_messages)){
        tabMsg = httpMessage.data.data.additional_messages + '\n' + tabMsg;
      }
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, tabMsg, true);
      this.setClientPK(httpMessage.data.data.client_primary_key);
      let {result} = httpMessage.data.data;
      let data = {
        ...this.startData,
        ...httpMessage.data.data,
      };
      data.primary_keys = (_.isEmpty(data.primary_keys) && data.has_oids) ? data.oids : data.primary_keys;
      data.can_edit = !_.isEmpty(data.primary_keys);
      /* View Data on a view reports can_insert false: rows can be edited
       and deleted through it, but not added. The Query Tool doesn't send
       the flag, so it follows can_edit. */
      data.can_insert = data.can_edit && data.can_insert !== false;
      let procColumns = this.processColumns(data);
      onResultsAvailable(data, procColumns, this.processRows(result, procColumns));
      this.setStartData(null);
      let planJson = this.getPlanJson(result, data);
      if(planJson) {
        onExplain(planJson);
      } else {
        onExplain(null);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.DATA_OUTPUT);
      }
    } else {
      if (httpMessage.data.data.result) {
        tabMsg = httpMessage.data.data.result + '\n\n' + tabMsg;
      }
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, tabMsg, true);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.MESSAGES);
      /* Clear the query data if the query has no result to display.*/
      onResultsAvailable(null, [], []);
    }
    if (transId == this.transId && connectionGen == this.connectionGen) {
      this.refreshObjectExplorer(httpMessage.data.data.object_changes, httpMessage.data.data.transaction_status);
    }
    return retMsg;
  }
}

function dataChangeReducer(state, action) {
  let dataChange = _.clone(state);
  let count;
  switch (action.type) {
  case 'updated':
    dataChange.updated[action.clientPK] = {
      ...dataChange.updated[action.clientPK],
      ...action.payload,
      data: {
        ...dataChange.updated[action.clientPK]?.data,
        ...action.payload.data,
      }
    };
    break;
  case 'added':
    action.add = action.add || {};
    action.remove = action.remove || [];
    dataChange.added = _.pickBy(dataChange.added, (_v, k)=>(action.remove.indexOf(k) == -1));
    dataChange.added_index = _.pickBy(dataChange.added_index, (v)=>(action.remove.indexOf(v) == -1));
    count = _.max(Object.keys(dataChange.added_index).map(k=>+k))||0;
    Object.keys(action.add).forEach((k)=>{
      dataChange.added_index[++count] = k;
    });
    dataChange.added = {
      ...dataChange.added,
      ...action.add,
    };
    break;
  case 'deleted':
    dataChange.deleted = _.pickBy(dataChange.deleted, (_v, k)=>(action.remove.indexOf(k) == -1));
    dataChange.deleted = {
      ...dataChange.deleted,
      ...action.add,
    };
    if(action.all) {
      dataChange.delete_all = true;
    } else {
      dataChange.delete_all = false;
    }
    break;
  case 'reset':
    dataChange = {
      updated: {},
      added: {},
      added_index: {},
      deleted: {},
      delete_all: false,
    };
    break;
  default:
    break;
  }

  return dataChange;
}

export function ResultSet() {

  const containerRef = React.useRef(null);
  const eventBus = useContext(QueryToolEventsContext);
  const queryToolCtx = useContext(QueryToolContext);
  const layoutDocker = useContext(LayoutDockerContext);
  const [loaderText, setLoaderText] = useState('');
  const [dataOutputQuery,setDataOutputQuery] = useState('');
  const [llmEnabled, setLlmEnabled] = useState(false);
  const [queryData, setQueryData] = useState(null);
  const [rows, setRows] = useState([]);
  const [columns, setColumns] = useState([]);
  const api = getApiInstance();
  const rsu = React.useRef(new ResultSetUtils(api, queryToolCtx, queryToolCtx.params.trans_id, queryToolCtx.params.is_query_tool));
  const [dataChangeStore, dispatchDataChange] = React.useReducer(dataChangeReducer, {});
  const [selectedRows, setSelectedRows] = useState(new Set());
  const [selectedColumns, setSelectedColumns] = useState(new Set());
  // NONE - no select, PAGE - show select all, ALL - select all.
  const [allRowsSelect, setAllRowsSelect] = useState('NONE');
  const modalId = MODAL_DIALOGS.QT_CONFIRMATIONS;
  // We'll use this track if any changes were saved.
  // It will help to decide whether results refresh is required or not on page change.
  const pageDataOutOfSync = useRef(false);

  const gridRef = useRef(null);
  const selectedCell = useRef([]);
  const selectedRange = useRef(null);
  const setSelectedCell = (val)=>{
    selectedCell.current=val;
    fireRowsColsCellChanged();
  };
  const setSelectedRange = (val)=>{
    if(val.startColumnIdx != val.endColumnIdx ||
      val.startRowIdx != val.endRowIdx) {
      selectedRange.current=val;
    } else {
      selectedRange.current=null;
    }
    fireRowsColsCellChanged();
  };
  const [rowsResetKey, setRowsResetKey] = useState(0);
  const [recordView, setRecordView] = useState(false);
  const recordViewRef = useRef(false);
  const [recordIdx, setRecordIdx] = useState(0);
  const [showColumnComments, setShowColumnComments] = useState(true);
  // null until fetched for the current columns.
  const [columnComments, setColumnComments] = useState(null);
  const [columnCommentsFailed, setColumnCommentsFailed] = useState(false);
  const lastScrollRef = useRef(null);
  const isResettingScroll = useRef(true);
  const pgAdmin = usePgAdmin();

  rsu.current.setEventBus(eventBus);
  rsu.current.setQtPref(queryToolCtx.preferences?.sqleditor);
  // To use setLoaderText to the ResultSetUtils.
  rsu.current.setLoaderText = setLoaderText;

  const isDataChangedRef = useRef(false);
  const lastGvSelectionRef = useRef({
    type: 'all',       // 'all' | 'rows' | 'columns' | 'range' | 'cell'
    geometryColumnKey: null,
    rowIndices: [],
    columnIndices: new Set(),
    rangeStartIdx: null,
    rangeEndIdx: null,
    cellIdx: null,
  });

  useEffect(()=>{
    isDataChangedRef.current = Boolean(_.size(dataChangeStore.updated) || _.size(dataChangeStore.added) || _.size(dataChangeStore.deleted));
  }, [dataChangeStore]);

  useEffect(()=>{
    recordViewRef.current = recordView;
  }, [recordView]);

  const fireRowsColsCellChanged = ()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.SELECTED_ROWS_COLS_CELL_CHANGED, selectedRows.size, selectedColumns.size, selectedRange.current, selectedCell.current?.length);
  };

  const resetSelectionAndChanges = ()=>{
    dispatchDataChange({type: 'reset'});
    setSelectedRows(new Set());
    setSelectedColumns(new Set());
  };

  const executionStartCallback = async (query, {
    explainObject, macroSQL, external=false, reconnect=false, executeCursor=false, refreshData=false
  })=>{
    const yesCallback = async ()=>{
      /* Reset */
      eventBus.fireEvent(QUERY_TOOL_EVENTS.HIGHLIGHT_ERROR, null);
      resetSelectionAndChanges();
      rsu.current.resetClientPKIndex();
      setLoaderText(gettext('Waiting for the query to complete...'));
      setDataOutputQuery(query);
      return await rsu.current.startExecution(
        query, explainObject, macroSQL,
        ()=>{
          setColumns([]);
          setRows([]);
        },
        {isQueryTool: queryToolCtx.params.is_query_tool, external: external, reconnect: reconnect, executeCursor: executeCursor, refreshData: refreshData}
      );
    };

    const pollCallback = async ()=>{
      rsu.current.pollForResult(
        (procQueryData, procColumns, procRows)=>{
          setRowsResetKey((prev)=>prev+1);
          // The new grid has no active cell. Not cleared on starting the query, as
          // the old grid sets it again whenever it renders.
          selectedCell.current = [];
          setQueryData(procQueryData);
          setRows(procRows);
          setColumns(procColumns);
        },
        (planJson)=>{
          /* No need to open if plan is empty */
          if(!layoutDocker.isTabOpen(PANELS.EXPLAIN) && !planJson) {
            return;
          }
          layoutDocker.openTab({
            id: PANELS.EXPLAIN,
            title: gettext('Explain'),
            content: <Explain
              plans={planJson}
              llmEnabled={llmEnabled}
              sql={dataOutputQuery}
              transId={queryToolCtx.params.trans_id}
              onInsertSQL={(sql) => {
                eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, sql, true);
              }}
            />,
            closable: true,
          }, PANELS.MESSAGES, 'after-tab', true);
        },
        ()=>{
          setColumns([]);
          setRows([]);
        },
        explainObject,
        {isQueryTool: queryToolCtx.params.is_query_tool, external: external, reconnect: reconnect, executeCursor: executeCursor}
      );
    };

    const executeAndPoll = async ()=>{
      await yesCallback().then((res)=>{
        if(res){
          pollCallback();
        } else {
          eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        }
      }).catch((err)=>{
        console.error(err);
      });
    };

    if(isDataChangedRef.current && !refreshData) {
      queryToolCtx.modal.confirm(
        gettext('Unsaved changes'),
        gettext('The data has been modified, but not saved. Are you sure you wish to discard the changes?'),
        executeAndPoll,
        function() {
          eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        }
      );
    } else {
      await executeAndPoll();
    }
  };

  const triggerFilter = async (include)=>{
    // The Single Record View shows no selected cell, and the one of the hidden
    // grid can be on another row.
    if(recordViewRef.current || _.isEmpty(selectedCell.current)) {
      return;
    }
    setLoaderText(gettext('Applying the new filter...'));
    try {
      let data = {
        [selectedCell.current[1].key]: selectedCell.current[0][selectedCell.current[1].key],
      };
      if(include) {
        await rsu.current.includeFilter(data);
      } else {
        await rsu.current.excludeFilter(data);
      }
      setLoaderText('');
      eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION);
    } catch(err) {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, err, {
        checkTransaction: true,
      });
      setLoaderText('');
    }
  };

  // Fetch LLM status on mount
  useEffect(()=>{
    api.get(url_for('llm.status'))
      .then((res)=>{
        if(res.data?.success && res.data?.data?.enabled) {
          setLlmEnabled(true);
        }
      })
      .catch(()=>{
        // LLM not available - this is fine
      });
  }, []);

  useEffect(()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_STOP_EXECUTION, async ()=>{
      try {
        await rsu.current.stopExecution();
        eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, CONNECTION_STATUS.TRANSACTION_STATUS_IDLE);
        eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
      } catch(e) {
        pgAdmin.Browser.notifier.errorText(parseApiError(e));
      }
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_END, ()=>{
      setLoaderText(null);
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS, async (dataFormat=DEFAULT_RESULT_DOWNLOAD_FORMAT)=>{
      const csvExtension = queryToolCtx.preferences?.sqleditor?.csv_field_separator === ',' ? '.csv': '.txt';
      let extension = {csv: csvExtension, json: '.json', xml: '.xml'}[dataFormat] ?? csvExtension;
      let fileName = 'data-' + new Date().getTime() + extension;
      if(!queryToolCtx.params.is_query_tool) {
        fileName = queryToolCtx.params.node_name + extension;
      }
      setLoaderText(gettext('Downloading results...'));
      await rsu.current.saveResultsToFile(fileName, (p)=>{
        setLoaderText(gettext('Downloading results(%s)...', p));
      }, dataFormat);
      setLoaderText('');
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_BINARY_DATA, async (rowPos, colPos)=>{
      let fileName = 'data-' + new Date().getTime();
      setLoaderText(gettext('Downloading results...'));
      await rsu.current.saveBinaryResultsToFile(fileName, rowPos, colPos, (p)=>{
        setLoaderText(gettext('Downloading results(%s)...', p));
      });
      setLoaderText('');
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SET_LIMIT, async (limit)=>{
      setLoaderText(gettext('Setting the limit on the result...'));
      try {
        await rsu.current.setLimit(limit);
        setLoaderText('');
        eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION);
      } catch(err) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, err, {
          checkTransaction: true,
        });
        setLoaderText('');
      }
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_REMOVE_FILTER, async ()=>{
      setLoaderText(gettext('Removing the filter...'));
      try {
        await rsu.current.removeFilter();
        setLoaderText('');
        eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION);
      } catch(err) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, err, {
          checkTransaction: true,
        });
        setLoaderText('');
      }
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_INCLUDE_EXCLUDE_FILTER, triggerFilter);

    eventBus.registerListener(QUERY_TOOL_EVENTS.GOTO_LAST_SCROLL, triggerResetScroll);

    eventBus.registerListener(QUERY_TOOL_EVENTS.ALL_PAGE_ROWS_SELECTED, (selectAll)=>{
      if(selectAll) {
        setAllRowsSelect('PAGE');
      } else {
        setAllRowsSelect('NONE');
      }
      setSelectedColumns(new Set());
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.ALL_ROWS_SELECTED, ()=>{
      setAllRowsSelect('ALL');
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.CLEAR_ROWS_SELECTED, ()=>{
      setSelectedRows(new Set());
      setAllRowsSelect('NONE');
    });
  }, []);

  useEffect(()=>{
    const deregExec = eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_START, executionStartCallback);
    return ()=>{
      deregExec();
    };
  }, [dataChangeStore, dataOutputQuery]);

  useEffect(()=>{
    fireRowsColsCellChanged();
    setAllRowsSelect('NONE');
  }, [selectedRows.size, selectedColumns.size]);

  useEffect(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.ALL_ROWS_SELECTED_STATUS, allRowsSelect);
  }, [allRowsSelect]);

  useEffect(()=>{
    rsu.current.setTransId(queryToolCtx.params.trans_id);
  }, [queryToolCtx.params.trans_id]);

  useEffect(()=>{
    return eventBus.registerListener(QUERY_TOOL_EVENTS.REINIT_QT_CONNECTION, ()=>{
      rsu.current.resetObjectChanges();
    });
  }, []);

  useEffect(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.RESET_GRAPH_VISUALISER, columns);
  }, [columns]);

  const fetchWindow = async (fromRownum, toRownum, callback)=>{
    let res = [];
    let newRows;
    let stale = false;
    setLoaderText(gettext('Fetching rows...'));
    try {
      res = await rsu.current.getWindowRows(fromRownum, toRownum);
      if(!res) {
        /* A newer result owns the grid and its loader, so leave both alone */
        stale = true;
        return;
      }
      resetSelectionAndChanges();
      newRows = rsu.current.processRows(res.data.data.result, columns);
      setRows([...newRows]);
      setQueryData((prev)=>({
        ...prev,
        pagination: res.data.data.pagination,
        rows_fetched_to: res.data.data.rows_fetched_to!=0 ? res.data.data.rows_fetched_to : prev.rows_fetched_to,
      }));
    } catch (e) {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR,
        e,
        {
          connectionLostCallback: ()=>{
            eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, rsu.current.query, {external: false, reconnect: true});
          },
          checkTransaction: true,
        }
      );
    } finally {
      if(!stale) {
        setLoaderText('');
      }
    }
    callback?.(newRows);
  };

  useEffect(()=>{
    let deregExecEnd;
    const deregFetch = eventBus.registerListener(QUERY_TOOL_EVENTS.FETCH_WINDOW, (...args)=>{
      const impl = ()=> {
        if(pageDataOutOfSync.current) {
          deregExecEnd = eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_END, (success)=>{
            if(!success) return;
            pageDataOutOfSync.current = false;
            fetchWindow(...args);
          }, true);
          eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, rsu.current.query, {refreshData: true});
          // executionStartCallback(rsu.current.query, {refreshData: true});
        } else {
          pageDataOutOfSync.current = false;
          fetchWindow(...args);
        }
      };

      if(isDataChangedRef.current) {
        queryToolCtx.modal.confirm(
          gettext('Unsaved changes'),
          gettext('The data has been modified, but not saved. Are you sure you wish to discard the changes?'),
          impl,
          function() {
            /* Do nothing */
          }
        );
      } else {
        impl();
      }
    });
    return ()=>{
      deregFetch();
      deregExecEnd?.();
    };
  }, [columns]);

  useEffect(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TOTAL_ROWS_COUNT, queryData?.rows_affected);
  }, [queryData?.rows_affected]);

  const warnSaveDataClose = ()=>{
    // No changes.
    if(!isDataChangedRef.current || !queryToolCtx.preferences?.sqleditor.prompt_save_data_changes) {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_SAVE_TEXT_CLOSE);
      return;
    }
    queryToolCtx.modal.showModal(gettext('Save data changes?'), (closeModal)=>(
      <ConfirmSaveContent
        closeModal={closeModal}
        text={gettext('The data has changed. Do you want to save changes?')}
        onDontSave={()=>{
          eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_SAVE_TEXT_CLOSE);
        }}
        onSave={async ()=>{
          await triggerSaveData();
          eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_SAVE_TEXT_CLOSE);
        }}
      />
    ), {id: modalId, onClose: ()=>queryToolCtx.keepTabInCloseBatch()});
  };
  useEffect(()=>{
    let isDirty = _.size(dataChangeStore.updated) || _.size(dataChangeStore.added) || _.size(dataChangeStore.deleted);
    eventBus.fireEvent(QUERY_TOOL_EVENTS.DATAGRID_CHANGED, isDirty, dataChangeStore);

    eventBus.registerListener(QUERY_TOOL_EVENTS.WARN_SAVE_DATA_CLOSE, warnSaveDataClose);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.WARN_SAVE_DATA_CLOSE, warnSaveDataClose);
    };
  }, [dataChangeStore]);

  const triggerSaveData = useLatestFunc(async ()=>{
    if(!_.size(dataChangeStore.updated) && !_.size(dataChangeStore.added) && !_.size(dataChangeStore.deleted)) {
      return;
    }
    rsu.current.historyQuerySource = QuerySources.SAVE_DATA;
    setLoaderText(gettext('Saving data...'));
    try {
      /* Convert the added info to actual rows */
      let added = {...dataChangeStore.added};
      /* Strip read-only columns (expression/alias columns in Query Tool)
       * from the new-row payload so the backend doesn't try to INSERT
       * them into the base table. Issue #9939. */
      let nonEditableKeys = new Set(
        columns.filter((c)=>c.can_edit === false).map((c)=>c.key)
      );
      Object.keys(added).forEach((clientPK)=>{
        let rowData = _.find(rows, (r)=>rowKeyGetter(r)==clientPK);
        added[clientPK].data = _.omitBy(
          rowData, (_v, k)=>nonEditableKeys.has(k)
        );
      });
      const transId = rsu.current.transId;
      const connectionGen = rsu.current.connectionGen;
      let {data: respData} = await rsu.current.saveData({
        updated: dataChangeStore.updated,
        deleted: dataChangeStore.deleted,
        delete_all: dataChangeStore.delete_all,
        added_index: dataChangeStore.added_index,
        added: added,
        columns: columns,
      });

      try {
        respData.data.query_results.forEach((r)=>{
          eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_HISTORY, {
            'status': r.status,
            'start_time': rsu.current.startTime,
            'query': r.sql,
            'row_affected': r.rows_affected,
            'total_time': null,
            'message': r.result,
            'query_source': QuerySources.SAVE_DATA,
            'is_pgadmin_query': true,
            'info': gettext('This query was generated by pgAdmin as part of a "Save Data" operation'),
          });
        });
      } catch {/* History errors should not bother others */}

      if(!respData.data.status) {
        pageDataOutOfSync.current = false;
        eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, respData.data.result);
        pgAdmin.Browser.notifier.errorText(respData.data.result, 20000);
        // If the transaction is not idle, notify the user that previous queries are not rolled back,
        // only the failed save queries.
        if (respData.data.transaction_status != CONNECTION_STATUS.TRANSACTION_STATUS_IDLE) {
          pgAdmin.Browser.notifier.info(gettext('Saving data changes was rolled back but the current transaction is ' +
                                'still active; previous queries are unaffected.'));
        }
        setLoaderText(null);
        return;
      }

      pageDataOutOfSync.current = true;
      // Update the rows in a grid after addition/update.
      // row_added holds the refetched row for an INSERT, and for an UPDATE
      // the row as saved, with the values that generated columns and
      // triggers set (it is null when the UPDATE could not return it).
      if(_.size(dataChangeStore.added) || _.size(dataChangeStore.updated)) {
        respData.data.query_results.forEach((qr)=>{
          if(!_.isNull(qr.row_added)) {
            let rowClientPK = Object.keys(qr.row_added)[0];
            setRows((prevRows)=>{
              let rowIdx = prevRows.findIndex((r)=>rowKeyGetter(r)==rowClientPK);
              if(rowIdx < 0) {
                return prevRows;
              }
              return [
                ...prevRows.slice(0, rowIdx),
                {
                  ...prevRows[rowIdx],
                  ...qr.row_added[rowClientPK],
                },
                ...prevRows.slice(rowIdx+1),
              ];
            });
          }
        });
      }
      let deletedKeys = Object.keys(dataChangeStore.deleted);
      if(deletedKeys.length == rows.length) {
        setRows([]);
      }
      else if(deletedKeys.length > 0) {
        setRows((prevRows)=>{
          return prevRows.filter((row)=>{
            return deletedKeys.indexOf(row[rsu.current.clientPK]) == -1;
          });
        });
        setColumns((prev)=>prev);
      }
      resetSelectionAndChanges();
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, respData.data.transaction_status);
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, '');
      setLoaderText(null);
      /* Saving may have committed the transaction of earlier queries */
      if (transId == rsu.current.transId && connectionGen == rsu.current.connectionGen) {
        rsu.current.refreshObjectExplorer(null, respData.data.transaction_status);
      }
      pgAdmin.Browser.notifier.success(gettext('Data saved successfully.'));
      if(respData.data.transaction_status > CONNECTION_STATUS.TRANSACTION_STATUS_IDLE) {
        pgAdmin.Browser.notifier.info(gettext('Auto-commit is off. You still need to commit changes to the database.'));
      }
    } catch (error) {
      pageDataOutOfSync.current = false;
      eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error, {
        checkTransaction: true,
      });
      setLoaderText(null);
    }
  });

  useEffect(()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_DATA, triggerSaveData);
    return ()=>eventBus.deregisterListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_DATA, triggerSaveData);
  }, [dataChangeStore, rows, columns]);

  const getRangeIndexes = ()=>{
    let startColumnIdx = Math.min(selectedRange.current.startColumnIdx, selectedRange.current.endColumnIdx);
    let endColumnIdx = Math.max(selectedRange.current.startColumnIdx, selectedRange.current.endColumnIdx);
    let startRowIdx = Math.min(selectedRange.current.startRowIdx, selectedRange.current.endRowIdx);
    let endRowIdx = Math.max(selectedRange.current.startRowIdx, selectedRange.current.endRowIdx);
    return [startColumnIdx, endColumnIdx, startRowIdx, endRowIdx];
  };

  const copyDataFunc = (withHeaders=false, format='text')=>{
    const queryToolPref = queryToolCtx.preferences.sqleditor;
    let copyData = new CopyData({
      quoting: queryToolPref.results_grid_quoting,
      quote_char: queryToolPref.results_grid_quote_char,
      field_separator: queryToolPref.results_grid_field_separator,
      quote_single_cell: queryToolPref.results_grid_quote_single_cell,
    });
    const copyRowsAs = (copyRows, copyCols)=>{
      if(format == 'markdown') {
        copyData.copyRowsToMarkdown(copyRows, copyCols);
      } else {
        copyData.copyRowsToCsv(copyRows, copyCols, withHeaders);
      }
    };
    let copyRows=[], copyCols=[];
    if(allRowsSelect == 'ALL' && !queryToolCtx.server_cursor) {
      /*
       * Only the current page is loaded, so load every row into the grid, as
       * editing the page range would, then select and copy them all.
       */
      eventBus.fireEvent(QUERY_TOOL_EVENTS.FETCH_WINDOW, 1, queryData?.rows_affected, (allRows)=>{
        if(!allRows?.length) {
          return;
        }
        setSelectedRows(new Set(allRows.map(rowKeyGetter)));
        copyRowsAs(allRows, columns);
      });
      return;
    } else if(selectedRows.size > 0) {
      copyCols = columns;
      copyRows = rows.filter((r)=>selectedRows.has(r[rsu.current.clientPK]));
    } else if(selectedColumns.size > 0) {
      /* Row num col is added by QueryDataGrid, index will be +1 */
      copyCols = _.filter(columns, (_c, i)=>selectedColumns.has(i+1));
      copyRows = _.map(rows, (r)=>_.pick(r, _.map(copyCols, (c)=>c.key)));
    } else if(selectedRange.current) {
      let [startColumnIdx, endColumnIdx, startRowIdx, endRowIdx] = getRangeIndexes();
      copyCols = _.filter(columns, (_c, i)=>{
        /* Row num col is added by QueryDataGrid, index will be +1 */
        let idx = i+1;
        return idx>=startColumnIdx && idx<=endColumnIdx;
      });
      copyRows = rows.slice(startRowIdx, endRowIdx+1);
    } else if(selectedCell.current[0] && selectedCell.current[1]) {
      copyCols = [selectedCell.current[1]];
      copyRows = [{[selectedCell.current[1].key]: selectedCell.current[0][selectedCell.current[1].key]}];
    }
    if(copyRows.length > 0 && copyCols.length >0) {
      copyRowsAs(copyRows, copyCols);
    }
  };

  const triggerDeleteRows = ()=>{
    if(!queryData.can_edit) {
      return;
    }
    let add = {};
    let remove = [];
    let selRowsData = rows.filter((r)=>selectedRows.has(r[rsu.current.clientPK]));
    let removeNewlyAdded = [];
    for(let row of selRowsData) {
      let clientPK = row[rsu.current.clientPK];
      if(clientPK in dataChangeStore.deleted) {
        remove.push(clientPK);
      } else if(clientPK in dataChangeStore.added) {
        /* If deleted from newly added */
        removeNewlyAdded.push(clientPK);
      } else {
        let primaryKeys = {};
        Object.keys(queryData.primary_keys).forEach((k)=>{
          primaryKeys[k] = row[k];
        });
        add[clientPK] = primaryKeys;
      }
    }
    if(removeNewlyAdded.length > 0) {
      dispatchDataChange({
        type: 'added',
        remove: removeNewlyAdded,
      });
      setRows((prev)=>{
        return prev.filter((r)=>removeNewlyAdded.indexOf(rowKeyGetter(r))==-1);
      });
      setSelectedRows((prev)=>{
        let newRows = new Set(prev);
        removeNewlyAdded.forEach((rowId)=>{
          if(newRows.has(rowId)) {
            newRows.delete(rowId);
          }
        });
        return newRows;
      });
    }

    dispatchDataChange({
      type: 'deleted',
      add: add,
      remove: remove,
      all: remove.length > 0 ? false : allRowsSelect == 'ALL',
    });
  };

  useEffect(()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.COPY_DATA, copyDataFunc);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.COPY_DATA, copyDataFunc);
    };
  }, [selectedRows, selectedColumns, columns, rows, allRowsSelect, queryData, queryToolCtx]);

  useEffect(()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_DELETE_ROWS, triggerDeleteRows);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.TRIGGER_DELETE_ROWS, triggerDeleteRows);
    };
  }, [selectedRows, queryData, dataChangeStore, rows, allRowsSelect]);

  useEffect(()=>{
    const triggerAddRows = (_rows, options)=>{
      if(!queryData?.can_insert) {
        return;
      }
      let insPosn = 0;
      if(selectedRows.size > 0) {
        let selectedRowsSorted = Array.from(selectedRows);
        selectedRowsSorted.sort();
        insPosn = _.findIndex(rows, (r)=>rowKeyGetter(r)==selectedRowsSorted[selectedRowsSorted.length-1])+1;
      }
      let byteaCellSelection = columns.filter(o=>o.type=='bytea');
      if (byteaCellSelection.length>0) {
        _rows = _rows.map(x=>{
          byteaCellSelection.forEach(r=>{
            x[r.pos]=null;
            return x;
          });
          return x;
        });
      }
      let newRows = rsu.current.processRows(_rows, columns, options);
      setRows((prev)=>[
        ...prev.slice(0, insPosn),
        ...newRows,
        ...prev.slice(insPosn)
      ]);
      let add = {};
      newRows.forEach((row)=>{
        add[rowKeyGetter(row)] = {
          err: false,
        };
      });
      dispatchDataChange({
        type: 'added',
        add: add,
      });
    };
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_ADD_ROWS, triggerAddRows);
    return ()=>eventBus.deregisterListener(QUERY_TOOL_EVENTS.TRIGGER_ADD_ROWS, triggerAddRows);
  }, [columns, selectedRows.size, queryData?.can_insert]);

  const gvColumnsSignature = React.useMemo(() => columns.map(c => c.key).join(','), [columns]);

  const openGeometryViewerTab = React.useCallback((column, rowsData) => {
    layoutDocker.openTab({
      id: PANELS.GEOMETRY,
      title: gettext('Geometry Viewer'),
      content: <GeometryViewer key={gvColumnsSignature} rows={rowsData} columns={columns} column={column}/>,
      closable: true,
    }, PANELS.MESSAGES, 'after-tab', true);
  }, [layoutDocker, columns]);

  // Handle manual Geometry Viewer opening.
  // Determines which rows to plot based on the current grid selection (rows, columns,
  // range, or cell) and stores the selection indices in lastGvSelectionRef so the
  // auto-update effect can re-apply the same selection on subsequent query re-runs.
  useEffect(()=>{
    const renderGeometries = (column)=>{
      const defaultSel = { geometryColumnKey: column?.key, rowIndices: [], columnIndices: new Set(), rangeStartIdx: null, rangeEndIdx: null, cellIdx: null };
      let selRowsData = rows;

      if(selectedRows.size > 0) {
        // Specific rows selected in the grid — plot only those rows
        const rowIndices = [];
        rows.forEach((r, i) => {
          if(selectedRows.has(rowKeyGetter(r))) {
            rowIndices.push(i);
          }
        });
        selRowsData = rowIndices.map(i => rows[i]);
        lastGvSelectionRef.current = { ...defaultSel, type: 'rows', rowIndices };
      } else if(selectedColumns.size > 0) {
        // Specific columns selected — plot all rows but only with selected column data
        let selectedCols = _.filter(columns, (_c, i) => selectedColumns.has(i + 1));
        selRowsData = _.map(rows, (r) => _.pick(r, _.map(selectedCols, (c) => c.key)));
        lastGvSelectionRef.current = { ...defaultSel, type: 'columns', columnIndices: new Set(selectedColumns) };
      } else if(selectedRange.current) {
        // Cell range selected — plot the rows within the range
        let [,, startRowIdx, endRowIdx] = getRangeIndexes();
        selRowsData = rows.slice(startRowIdx, endRowIdx + 1);
        lastGvSelectionRef.current = { ...defaultSel, type: 'range', rangeStartIdx: startRowIdx, rangeEndIdx: endRowIdx };
      } else if(selectedCell.current?.[0]) {
        // Single cell selected — plot only that row
        const cellIdx = rows.indexOf(selectedCell.current[0]);
        selRowsData = [selectedCell.current[0]];
        lastGvSelectionRef.current = { ...defaultSel, type: 'cell', cellIdx: cellIdx >= 0 ? cellIdx : null };
      } else {
        // No selection — plot all rows
        lastGvSelectionRef.current = { ...defaultSel, type: 'all' };
      }

      openGeometryViewerTab(column, selRowsData);
    };
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_RENDER_GEOMETRIES, renderGeometries);
    return ()=>eventBus.deregisterListener(QUERY_TOOL_EVENTS.TRIGGER_RENDER_GEOMETRIES, renderGeometries);
  }, [openGeometryViewerTab, eventBus, rows, columns, selectedRows, selectedColumns]);

  // Auto-update Geometry Viewer when rows/columns change
  useEffect(()=>{
    if(layoutDocker.isTabOpen(PANELS.GEOMETRY)) {
      const lastGeomKey = lastGvSelectionRef.current.geometryColumnKey;
      const matchedGeomCol = lastGeomKey
        ? columns.find(c => c.key === lastGeomKey && (c.cell === 'geometry' || c.cell === 'geography'))
        : null;

      if(matchedGeomCol) {
        // Previously plotted geometry column still exists → re-apply selection and re-render
        const lastSel = lastGvSelectionRef.current;
        let selRowsData = rows;

        // Re-apply row selection — plot only previously selected rows if indices are still valid
        if(lastSel.type === 'rows' && lastSel.rowIndices.length > 0) {
          if(lastSel.rowIndices.every(idx => idx < rows.length)) {
            selRowsData = lastSel.rowIndices.map(idx => rows[idx]);
          }
        // Re-apply column selection — filter each row to only the previously selected columns
        } else if(lastSel.type === 'columns' && lastSel.columnIndices.size > 0) {
          let selectedCols = _.filter(columns, (_c, i) => lastSel.columnIndices.has(i + 1));
          if(selectedCols.length > 0) {
            selRowsData = _.map(rows, (r) => _.pick(r, _.map(selectedCols, (c) => c.key)));
          }
        // Re-apply range selection — plot the previously selected row range if bounds are still valid
        } else if(lastSel.type === 'range' && lastSel.rangeStartIdx != null) {
          if(lastSel.rangeStartIdx < rows.length && lastSel.rangeEndIdx < rows.length) {
            selRowsData = rows.slice(lastSel.rangeStartIdx, lastSel.rangeEndIdx + 1);
          }
        // Re-apply single cell selection — plot the row of the previously selected cell if still valid
        } else if(lastSel.type === 'cell' && lastSel.cellIdx != null) {
          if(lastSel.cellIdx < rows.length) {
            selRowsData = [rows[lastSel.cellIdx]];
          }
        }
        // If any validation fails above, selRowsData remains as all rows (default)
        openGeometryViewerTab(matchedGeomCol, selRowsData);
      } else {
        // Previously plotted geometry column not found - clear GV
        openGeometryViewerTab(null, []);
      }
    }
  }, [rows, columns, layoutDocker]);

  const triggerResetScroll = () => {
    // Reset the scroll position to previously saved location.
    if (lastScrollRef.current) {
      isResettingScroll.current = false;
      setTimeout(() => {
        lastScrollRef.current.ref.currentTarget.scroll({
          top: lastScrollRef.current.top,
          left: lastScrollRef.current.left,
        });
        isResettingScroll.current = true;
      }, 1);
    }
  };


  const onRowsChange = (newRows, otherInfo)=>{
    let row = newRows[otherInfo.indexes[0]];
    let clientPK = rowKeyGetter(row);

    // Check if column is pk and value is null set it to default value.
    if(otherInfo.column.has_default_val && _.isNull(row[otherInfo.column.key]) && otherInfo.column.key in queryData.primary_keys) {
      row[otherInfo.column.key] = undefined;
    }

    if(clientPK in (dataChangeStore.added || {})) {
      /* No need to track this */
    } else if(clientPK in (dataChangeStore.updated || {})) {
      dispatchDataChange({
        type: 'updated',
        clientPK: clientPK,
        payload: {
          data: {[otherInfo.column.key]: row[otherInfo.column.key]},
        }
      });
    } else {
      let oldRow = rows[otherInfo.indexes[0]];
      /* If there are no primary keys, then discard */
      if(queryData.can_edit) {
        let primaryKeys = {};
        Object.keys(queryData.primary_keys).forEach((k)=>{
          primaryKeys[k] = oldRow[k];
        });
        dispatchDataChange({
          type: 'updated',
          clientPK: clientPK,
          payload: {
            err: false,
            data: {[otherInfo.column.key]: row[otherInfo.column.key]},
            primary_keys: primaryKeys,
          }
        });
      }
    }
    setRows(newRows);
  };

  useEffect(()=>{
    const showGraphVisualiser = async ()=>{
      layoutDocker.openTab({
        id: PANELS.GRAPH_VISUALISER,
        title: gettext('Graph Visualiser'),
        content: <GraphVisualiser initColumns={columns}  />,
        closable: true,
      }, PANELS.MESSAGES, 'after-tab', true);
    };

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_GRAPH_VISUALISER, showGraphVisualiser);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.TRIGGER_GRAPH_VISUALISER, showGraphVisualiser);
    };
  }, [columns]);

  const rowKeyGetter = React.useCallback((row)=>row[rsu.current.clientPK]);

  // Rows can go away, eg. on deleting a newly added row.
  const recordRowIdx = Math.max(Math.min(recordIdx, rows.length - 1), 0);
  const recordKey = recordView && rows[recordRowIdx] ? rowKeyGetter(rows[recordRowIdx]) : null;

  const toggleRecordView = ()=>{
    if(!recordView) {
      // Start from the first selected row or the row of the selected cell. The
      // rows go first, as in Copy, because the view itself selects them.
      let idx = -1;
      if(selectedRows.size > 0) {
        idx = rows.findIndex((r)=>selectedRows.has(rowKeyGetter(r)));
      } else if(selectedCell.current?.[0]) {
        const cellRowKey = rowKeyGetter(selectedCell.current[0]);
        idx = rows.findIndex((r)=>rowKeyGetter(r)==cellRowKey);
      }
      setRecordIdx(Math.max(idx, 0));
    } else {
      // Leave the grid on the viewed row, but not selected. Else that selection
      // would win over a cell clicked later when the view is opened again.
      setSelectedRows(new Set());
      if(rows.length > 0) {
        gridRef.current?.setActivePosition({idx: selectedCell.current?.[1]?.idx ?? 1, rowIdx: recordRowIdx});
        gridRef.current?.scrollToCell({rowIdx: recordRowIdx});
      }
    }
    setRecordView((prev)=>!prev);
  };

  useEffect(()=>{
    // Copy and Delete work on the grid selection, so keep exactly the viewed
    // row selected, also after a save or a page change has cleared it.
    if(_.isNull(recordKey)) {
      return;
    }
    // Must not be left at ALL, or Delete would delete the whole result set.
    setAllRowsSelect('NONE');
    if(selectedColumns.size > 0) {
      setSelectedColumns(new Set());
    }
    if(selectedRows.size != 1 || !selectedRows.has(recordKey)) {
      setSelectedRows(new Set([recordKey]));
    }
  }, [recordKey, selectedRows, selectedColumns]);

  useEffect(()=>{
    // A new result set or page is loaded.
    setRecordIdx(0);
  }, [rowsResetKey, queryData?.pagination?.rows_from]);

  useEffect(()=>{
    setColumnComments(null);
  }, [columns]);

  useEffect(()=>{
    if(!recordView || !showColumnComments || columnComments) {
      return;
    }
    let cancelled = false;
    setColumnCommentsFailed(false);
    rsu.current.getColumnComments(columns)
      .then((comments)=>{
        !cancelled && setColumnComments(comments);
      })
      .catch((err)=>{
        console.error(err);
        // Not stored as fetched, so that opening the view or showing the
        // comments again retries.
        !cancelled && setColumnCommentsFailed(true);
      });
    return ()=>{
      cancelled = true;
    };
  }, [recordView, showColumnComments, columnComments, columns]);

  return (
    <StyledBox ref={containerRef} tabIndex="0">
      <Loader message={loaderText} />
      {!queryData && !loaderText &&
        <EmptyPanelMessage text={gettext('No data output. Execute a query to get output.')}/>
      }
      {queryData && <>
        <ResultSetToolbar containerRef={containerRef} query={dataOutputQuery}
          canEdit={queryData.can_edit} canInsert={queryData.can_insert && !recordView} totalRowCount={queryData?.rows_affected}
          pagination={queryData?.pagination ?? {}} allRowsSelect={allRowsSelect}
          recordView={recordView} onRecordViewToggle={toggleRecordView}
        />
        {recordView &&
        <Box sx={{flexGrow: '1', minHeight: '0'}}>
          <RecordView
            rows={rows}
            columns={columns}
            rowIdx={recordRowIdx}
            onRowIdxChange={setRecordIdx}
            startRowNum={queryData?.pagination?.rows_from}
            dataChangeStore={dataChangeStore}
            rowKeyGetter={rowKeyGetter}
            columnComments={columnComments}
            columnCommentsFailed={columnCommentsFailed}
            showComments={showColumnComments}
            onShowCommentsChange={setShowColumnComments}
            fontScale={queryToolCtx.preferences?.sqleditor?.results_grid_font_size}
          />
        </Box>}
        {/* Hidden rather than unmounted, so that the grid keeps its state. */}
        <Box
          sx={{
            flexGrow: '1',
            minHeight: '0',
            display: recordView ? 'none' : 'block'
          }}>
          <QueryToolDataGrid
            columns={columns}
            rows={rows}
            totalRowCount={queryData?.rows_affected}
            startRowNum={queryData?.pagination?.rows_from}
            columnWidthBy={
              queryToolCtx.preferences?.sqleditor?.column_data_auto_resize == 'by_data' ?
                queryToolCtx.preferences.sqleditor.column_data_max_width :
                queryToolCtx.preferences?.sqleditor?.column_data_auto_resize
            }
            maxColumnDataDisplayLength={queryToolCtx.preferences?.sqleditor?.max_column_data_display_length}
            key={rowsResetKey}
            gridRef={gridRef}
            hidden={recordView}
            rowKeyGetter={rowKeyGetter}
            onRowsChange={onRowsChange}
            dataChangeStore={dataChangeStore}
            selectedRows={selectedRows}
            onSelectedRowsChange={setSelectedRows}
            selectedColumns={selectedColumns}
            onSelectedColumnsChange={setSelectedColumns}
            onSelectedCellChange={setSelectedCell}
            onSelectedRangeChange={setSelectedRange}
            stripedRows={queryToolCtx.preferences?.sqleditor?.striped_rows}
            fontScale={queryToolCtx.preferences?.sqleditor?.results_grid_font_size}
          />
        </Box>
      </>}
    </StyledBox>
  );
}
