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
import ResultSetTabs from './ResultSetTabs';
import { applySave, batchSummary, editPermissions, getManifest, isDirty, resultParams, resultUrl, retainsResults, SavedChanges, statementStatus } from './resultSets';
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
import { usePgAdmin } from '../../../../../../static/js/PgAdminProvider';
import pgAdmin from 'sources/pgadmin';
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
    this.requestId = 0;
    this.manifest = null;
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
    const execution = ++this.executionCount;
    this.requestId++;
    this.isQueryTool = flags.isQueryTool;
    this.multiResults = flags.isQueryTool && this.qtPref?.multi_result_sets !== false;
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
    try {
      let {data: httpMessageData} = await this.postExecutionApi(query, explainObject, flags.isQueryTool, flags.reconnect);

      if (execution !== this.executionCount) return;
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
      if (execution !== this.executionCount) return;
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

  poll() {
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
            'trans_id': this.transId,
          })
        ));
      }, delay);
    });
  }

  handlePollError(error, explainObject, flags) {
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

  async pollForResult(onResultsAvailable, onExplain, onPollError, explainObject, flags) {
    const execution = this.executionCount;
    try {
      let httpMessage = await this.poll();
      if (execution !== this.executionCount) return;
      let msg = '';
      if (ResultSetUtils.isQueryFailed(httpMessage)) {
        onPollError();
        this.handlePollError({response: httpMessage}, explainObject, flags);
        return;
      }
      if(httpMessage.data.data.notifies) {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_NOTICE, httpMessage.data.data.notifies);
      }

      if (ResultSetUtils.isQueryFinished(httpMessage)) {
        this.setEndTime(new Date());
        msg = this.queryFinished(httpMessage, onResultsAvailable, onExplain);
      } else if (ResultSetUtils.isQueryStillRunning(httpMessage)) {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, httpMessage.data.data.transaction_status);
        if(httpMessage.data.data.result) {
          this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, httpMessage.data.data.result, true);
        }
        return Promise.resolve(this.pollForResult(onResultsAvailable, onExplain, onPollError, explainObject, flags));
      } else if (ResultSetUtils.isConnectionToServerLostWhilePolling(httpMessage)) {
        if (this.manifest) onPollError();
        this.setEndTime(new Date());
        msg = httpMessage.data.data.result;
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, msg, true);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TASK_END, gettext('Connection Error'), this.endTime);
      } else if (ResultSetUtils.isQueryCancelled(httpMessage)) {
        if (this.manifest) onPollError();
        this.setEndTime(new Date());
        msg = httpMessage.data.data.result || gettext('Execution Cancelled!');
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, httpMessage.data.data.result || gettext('Execution Cancelled!'), true);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TASK_END, gettext('Execution Cancelled'), this.endTime);
      }
      if(ResultSetUtils.isQueryFinished(httpMessage) && this.qtPref?.query_success_notification) {
        pgAdmin.Browser.notifier.success(msg);
      }
      if(!ResultSetUtils.isQueryStillRunning(httpMessage) && this.historyQuerySource) {
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_HISTORY, {
          status: ResultSetUtils.isQueryFinished(httpMessage),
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
      if (execution !== this.executionCount) return;
      onPollError();
      this.handlePollError(error, explainObject, flags);
    }
  }

  canRefreshQuery() {
    // Refresh replays SQL. Even a single editable result may be preceded
    // by a command with side effects.
    return !this.manifest || (!this.manifest.multiple && !this.manifest.readOnly && this.manifest.sets.length === 1);
  }

  async getResultSet(index) {
    const url = url_for('sqleditor.result_set', {
      trans_id: this.transId, execution_id: this.manifest.id, index,
    });
    const res = await this.api.get(url);
    const data = res.data.data;
    if (!data?.colinfo) throw new Error(data?.result || gettext('Failed to fetch rows.'));
    return data;
  }

  async getWindowRows(fromRownum, toRownum, request = ++this.requestId) {
    let url = url_for('sqleditor.fetch_window', {
      'trans_id': this.transId,
      'from_rownum': fromRownum,
      'to_rownum': toRownum,
    });
    const executionCount = this.executionCount;
    const res = await this.api.get(resultUrl(url, resultParams(this.manifest)));
    if (request !== this.requestId) return null;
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
            const cancel = () => {
              this.setLoaderText(null);
              resolve(null);
            };
            connectServerModal(
              this.queryToolCtx.modal,
              error.response?.data?.result,
              (formData) => {
                connectServer(
                  this.api,
                  this.queryToolCtx.modal,
                  this.queryToolCtx.params.sid,
                  this.queryToolCtx.params.user,
                  formData,
                  () => {
                    pgAdmin.Browser.notifier.success(gettext('Server Connected.'));
                    resolve(this.saveData(reqData));
                  },
                  cancel
                ).catch(reject);
              },
              cancel
            );
          });
        } else if (error.response && ResultSetUtils.wasDatabaseConnectionLost(error)) {
          // Handle 503: Fire HANDLE_API_ERROR and wait for connectionLostCallback.
          return new Promise((resolve, reject) => {
            let retrying = false;
            this.eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error, {
              connectionLostCallback: async () => {
                retrying = true;
                try {
                  // Retry saveData with connect=1
                  let retryRespData = await this.saveData(reqData, true);
                  resolve(retryRespData);
                } catch (retryError) {
                  reject(retryError);
                }
              },
              checkTransaction: true,
              cancelCallback: () => {
                // Continue also closes the confirmation dialog.
                if (retrying) return;
                this.setLoaderText(null);
                resolve(null);
              }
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
          body: JSON.stringify({...resultParams(this.manifest), filename: fileName, query_commited: this.hasQueryCommitted, format: dataFormat})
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
          body: JSON.stringify({...resultParams(this.manifest), filename: fileName, rowpos: rowPos, colpos: colPos})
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
      'isPK': isPK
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

  prepareGrid(data) {
    this.resetClientPKIndex();
    this.setClientPK(data.client_primary_key);
    data.primary_keys = (_.isEmpty(data.primary_keys) && data.has_oids) ? data.oids : data.primary_keys;
    Object.assign(data, editPermissions(data, this.manifest, this.qtPref?.multi_result_sets_editable));
    const columns = this.processColumns(data);
    return [data, columns, this.processRows(data.result, columns)];
  }

  queryFinished(httpMessage, onResultsAvailable, onExplain) {
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END, true);
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, httpMessage.data.data.transaction_status);
    this.eventBus.fireEvent(QUERY_TOOL_EVENTS.TASK_END, gettext('Query complete'), this.endTime);

    let retMsg, tabMsg;
    retMsg = tabMsg = gettext('Query returned successfully in %s.', this.queryRunTime());

    const payload = httpMessage.data.data;
    if (retainsResults(this.manifest, payload)) {
      // Transaction control changed the connection, not the displayed snapshot.
      this.setStartData(null);
      this.manifest = {...this.manifest, readOnly: true};
      this.onRetained?.();
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, payload.result || tabMsg, true);
      return retMsg;
    }
    this.manifest = getManifest(payload, this.multiResults);
    const batch = this.manifest?.sets.length > 1;
    if (batch) {
      retMsg = batchSummary(this.manifest.sets);
      const lines = this.manifest.sets.map(statementStatus);
      if (payload.additional_messages) lines.unshift(payload.additional_messages);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, lines.join('\n') + '\n', true);
    }

    if (httpMessage.data.data?.server_cursor) {
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SERVER_CURSOR, httpMessage.data.data?.server_cursor);
    }
    const explainResults = payload.explain_results;
    let manualPlan = null;
    if(this.hasResultsToDisplay(httpMessage.data.data)) {
      if (!batch) {
        let msg1 = gettext('Successfully run. Total query runtime: %s.', this.queryRunTime());
        let msg2 = gettext('%s rows affected.', httpMessage.data.data?.rows_affected);
        retMsg = msg1 + ' ' + msg2;
        tabMsg = msg1 + '\n' + msg2;
        if(!_.isNull(httpMessage.data.data.additional_messages)){
          tabMsg = httpMessage.data.data.additional_messages + '\n' + tabMsg;
        }
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, tabMsg, true);
      }
      const {result} = payload;
      // The Query Tool start response predates discovery of editable keys.
      // Only the finished response may veto editing there. View Data knows
      // its permissions at start.
      const data = {...this.startData, ...payload};
      if (this.isQueryTool) data.can_edit = payload.can_edit;
      onResultsAvailable(...this.prepareGrid(data));
      this.setStartData(null);
      if (!explainResults?.length) manualPlan = this.getPlanJson(result, data);
    } else {
      if (!batch) {
        if (payload.result) tabMsg = payload.result + '\n\n' + tabMsg;
        this.eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, tabMsg, true);
      }
      this.setStartData(null);
      onResultsAvailable(null, [], []);
    }

    // A final command may have no columns, even when other statements
    // returned plans. Explicit Explain results take priority over grid JSON.
    if (explainResults?.length || manualPlan) {
      onExplain(explainResults?.length ? explainResults : manualPlan);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.EXPLAIN);
    } else if (this.hasResultsToDisplay(payload) || batch) {
      onExplain(null);
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.DATA_OUTPUT);
    } else {
      this.eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.MESSAGES);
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
  case 'restore':
    dataChange = action.changes;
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
  const [manifest, setManifest] = useState(null);
  const command = manifest?.command;
  // The result sets that are not shown. Those with unsaved changes are kept
  // apart, as only the others may be dropped and fetched again.
  const windows = useRef(new Map());
  const drafts = useRef(new Map());
  const savedChanges = useRef(new Map());
  // The shown rows without the unsaved changes.
  const savedRows = useRef([]);
  const saving = useRef(null);
  const pendingLimit = useRef(null);
  const queuedExecution = useRef(null);
  const lastSaveStatus = useRef(null);
  const pendingScroll = useRef(null);
  const executing = useRef(false);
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
  const lastScrollRef = useRef(null);
  const isResettingScroll = useRef(true);
  const pgAdmin = usePgAdmin();

  rsu.current.queryToolCtx = queryToolCtx;
  rsu.current.isQueryTool = queryToolCtx.params.is_query_tool;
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
    isDataChangedRef.current = isDirty(dataChangeStore);
  }, [dataChangeStore]);

  const hasUnsaved = ()=>isDataChangedRef.current || drafts.current.size > 0;

  const fireRowsColsCellChanged = ()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.SELECTED_ROWS_COLS_CELL_CHANGED, selectedRows.size, selectedColumns.size, selectedRange.current, selectedCell.current?.length);
  };

  // Event listeners, including keyboard shortcuts, can outlive a tab switch.
  const showingCommand = ()=>Boolean(rsu.current.manifest?.command);

  const resetSelectionAndChanges = ()=>{
    dispatchDataChange({type: 'reset'});
    isDataChangedRef.current = false;
    setSelectedRows(new Set());
    setSelectedColumns(new Set());
  };

  const forgetWindows = ()=>{
    windows.current.clear();
    drafts.current.clear();
    savedChanges.current.clear();
  };

  const lockQueryData = data=>data && {...data, can_edit: false, can_insert: false, primary_keys: null};
  const lockColumns = cols=>cols.some(col=>col.can_edit) ? cols.map(col=>({...col, can_edit: false})) : cols;
  const lockWindow = win=>({...win, queryData: lockQueryData(win.queryData), columns: lockColumns(win.columns)});

  rsu.current.onRetained = ()=>{
    // The rows stay, but not the changes that were not saved.
    discardAll();
    setManifest(rsu.current.manifest);
    setQueryData(lockQueryData);
    setColumns(lockColumns);
    for (const kept of [windows.current, drafts.current]) {
      kept.forEach((win, index)=>kept.set(index, lockWindow(win)));
    }
    pageDataOutOfSync.current = false;
  };

  // The server no longer has this result set. The unsaved values stay, so that
  // they can be copied.
  const markExpired = index=>{
    if (index === rsu.current.manifest?.active) {
      setQueryData(lockQueryData);
      setColumns(lockColumns);
    } else if (drafts.current.has(index)) {
      drafts.current.set(index, lockWindow(drafts.current.get(index)));
    }
  };

  const currentWindow = useLatestFunc(()=>{
    const grid = containerRef.current?.querySelector('[role="grid"]');
    return {
      index: rsu.current.manifest?.active, queryData, columns, rows, selectedRows, selectedColumns,
      changes: dataChangeStore, savedRows: savedRows.current,
      scroll: {top: grid?.scrollTop || 0, left: grid?.scrollLeft || 0},
      clientPK: rsu.current.clientPK, clientPKLastIndex: rsu.current.clientPKLastIndex,
    };
  });

  const keepWindow = win=>{
    if (isDirty(win.changes)) {
      drafts.current.set(win.index, win);
      return;
    }
    const cache = windows.current;
    cache.set(win.index, win);
    // Keep at most two inactive windows plus the visible grid, and those with
    // saved changes, as rows that were added cannot be fetched again.
    const spare = [...cache.keys()].filter(index=>!savedChanges.current.has(index));
    if (spare.length > 2) cache.delete(spare[0]);
  };

  React.useLayoutEffect(()=>{
    const position = pendingScroll.current;
    if (position) {
      const grid = containerRef.current?.querySelector('[role="grid"]');
      if (grid) {
        grid.scrollTop = position.top;
        grid.scrollLeft = position.left;
      }
      pendingScroll.current = null;
    }
  }, [rowsResetKey]);

  const clearOutput = ()=>{
    pageDataOutOfSync.current = false;
    rsu.current.manifest = null;
    forgetWindows();
    setManifest(null);
    setQueryData(null);
    setColumns([]);
    setRows([]);
    resetSelectionAndChanges();
  };

  const displayGrid = (data, nextColumns, nextRows, saved)=>{
    pendingScroll.current = saved?.scroll;
    selectedCell.current = [];
    selectedRange.current = null;
    setAllRowsSelect('NONE');
    resetSelectionAndChanges();
    if (saved) {
      setSelectedRows(saved.selectedRows);
      setSelectedColumns(saved.selectedColumns);
      if (isDirty(saved.changes)) {
        dispatchDataChange({type: 'restore', changes: saved.changes});
        isDataChangedRef.current = true;
      }
    }
    savedRows.current = saved?.savedRows ?? nextRows;
    setRowsResetKey(prev=>prev + 1);
    setQueryData(data);
    setColumns(nextColumns);
    setRows(nextRows);
    setManifest(rsu.current.manifest);
  };

  const withSavedChanges = (nextRows, index=rsu.current.manifest?.active, from=1)=>
    savedChanges.current.get(index)?.apply(nextRows, from) ?? nextRows;

  const selectResult = async index=>{
    const utils = rsu.current;
    if (executing.current || saving.current) return;
    const request = ++utils.requestId;
    const item = manifest.sets.find(entry=>entry.index === index);
    if (item.kind === 'command' || index === manifest.active) {
      // No request, remount or edit reset for a local command summary.
      utils.manifest = {...manifest, command: item.kind === 'command' ? item : null};
      setManifest(utils.manifest);
      setLoaderText('');
      return;
    }
    const saved = drafts.current.get(index) ?? windows.current.get(index);
    // The shown result set is put aside once the other one is there.
    const showNext = (previous, ...args)=>{
      drafts.current.delete(index);
      windows.current.delete(index);
      if (previous) keepWindow({...previous, index: manifest.active});
      utils.manifest = next;
      if (saved) {
        utils.clientPK = saved.clientPK;
        utils.clientPKLastIndex = saved.clientPKLastIndex;
      }
      displayGrid(...args);
    };
    const next = {...manifest, active: index, command: null};
    try {
      if (saved) {
        showNext(queryData && currentWindow(), saved.queryData, saved.columns, saved.rows, saved);
      } else {
        setLoaderText(gettext('Fetching rows...'));
        const data = await utils.getResultSet(index);
        if (request !== utils.requestId) return;
        const previous = queryData && currentWindow();
        const [nextData, nextColumns, nextRows] = utils.prepareGrid({...data});
        showNext(previous, nextData, nextColumns, withSavedChanges(nextRows, index));
      }
    } catch (error) {
      if (request !== utils.requestId) return;
      utils.manifest = manifest;
      if (error.response?.status === 410) {
        const updated = {...manifest, sets: manifest.sets.map(item =>
          item.index === index ? {...item, available: false} : item)};
        utils.manifest = updated;
        setManifest(updated);
        pgAdmin.Browser.notifier.errorText(gettext('Result expired. Run the script again.'));
      } else {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error);
      }
    } finally {
      if (request === utils.requestId) setLoaderText('');
    }
  };

  const executionStartCallback = async (query, {
    explainObject, macroSQL, external=false, reconnect=false, executeCursor=false, refreshData=false
  })=>{
    const yesCallback = async ()=>{
      /* Reset */
      eventBus.fireEvent(QUERY_TOOL_EVENTS.HIGHLIGHT_ERROR, null);
      setLoaderText(gettext('Waiting for the query to complete...'));
      return await rsu.current.startExecution(
        query, explainObject, macroSQL, clearOutput,
        {isQueryTool: queryToolCtx.params.is_query_tool, external: external, reconnect: reconnect, executeCursor: executeCursor, refreshData: refreshData}
      );
    };

    const pollCallback = async ()=>{
      rsu.current.pollForResult(
        (procQueryData, procColumns, procRows)=>{
          forgetWindows();
          setDataOutputQuery(query);
          displayGrid(procQueryData, procColumns, procRows);
        },
        (planJson)=>{
          /* No need to open if plan is empty */
          if(!layoutDocker.isTabOpen(PANELS.EXPLAIN) && !planJson) {
            return;
          }
          const statements = planJson?.[0]?.status ? planJson : null;
          layoutDocker.openTab({
            id: PANELS.EXPLAIN,
            title: gettext('Explain'),
            content: <Explain
              key={rsu.current.executionCount}
              explainResults={statements}
              plans={statements ? undefined : planJson}
              llmEnabled={llmEnabled}
              sql={query}
              transId={queryToolCtx.params.trans_id}
              onInsertSQL={(sql) => {
                eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, sql, true);
              }}
            />,
            closable: true,
          }, PANELS.MESSAGES, 'after-tab', true);
        },
        clearOutput,
        explainObject,
        {isQueryTool: queryToolCtx.params.is_query_tool, external: external, reconnect: reconnect, executeCursor: executeCursor}
      );
    };

    // Cancellation must cover the confirmation itself, including Save All.
    const token = {};
    queuedExecution.current = token;
    const cancelQueued = ()=>{
      if (queuedExecution.current !== token) return;
      queuedExecution.current = null;
      eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
    };
    const executeAndPoll = async ()=>{
      if (queuedExecution.current !== token) return;
      const generation = rsu.current.executionCount;
      // Discard cannot cancel a save already sent to the server. Let it
      // record its history and transaction status before replacing the grid.
      while (saving.current || pendingLimit.current) {
        try {
          await (pendingLimit.current || saving.current);
        } catch {
          if (queuedExecution.current !== token) return;
          // The limit handler reports the error. Never run with a stale limit.
          if (!pendingLimit.current) return cancelQueued();
        }
        // A tab may close or change connections while the request is pending.
        if (queuedExecution.current !== token) return;
        if (generation !== rsu.current.executionCount) return cancelQueued();
      }
      queuedExecution.current = null;
      if (!refreshData) pageDataOutOfSync.current = false;
      executing.current = true;
      const starting = yesCallback();
      const execution = rsu.current.executionCount;
      await starting.then((res)=>{
        if (execution !== rsu.current.executionCount) return;
        if(res){
          pollCallback();
        } else {
          eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        }
      }).catch((err)=>{
        console.error(err);
      });
    };

    if (rsu.current.manifest?.multiple && (saving.current || hasUnsaved())) {
      // EXECUTION_END must come after everyone has handled EXECUTION_START.
      await Promise.resolve();
      if (queuedExecution.current !== token) return;
      if (saving.current || !await confirmUnsaved()) return cancelQueued();
      await executeAndPoll();
    } else if(isDataChangedRef.current && !refreshData) {
      let confirmed = false;
      queryToolCtx.modal.confirm(
        gettext('Unsaved changes'),
        gettext('The data has been modified, but not saved. Are you sure you wish to discard the changes?'),
        ()=>{
          confirmed = true;
          return executeAndPoll();
        },
        ()=>{
          // ModalProvider closes the dialog on Yes as well as No.
          if (!confirmed) cancelQueued();
        }
      );
    } else {
      await executeAndPoll();
    }
  };

  const triggerFilter = async (include)=>{
    if (showingCommand()) return;
    if(_.isEmpty(selectedCell.current)) {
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
      if (queuedExecution.current) {
        // No query has been submitted. Cancelling on the server could
        // interrupt the save we are waiting for.
        queuedExecution.current = null;
        eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
        return;
      }
      try {
        await rsu.current.stopExecution();
        eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, CONNECTION_STATUS.TRANSACTION_STATUS_IDLE);
        eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_END);
      } catch(e) {
        pgAdmin.Browser.notifier.errorText(parseApiError(e));
      }
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_END, ()=>{
      executing.current = false;
      setLoaderText(null);
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS, async (dataFormat=DEFAULT_RESULT_DOWNLOAD_FORMAT)=>{
      if (showingCommand()) return eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS_END);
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
      if (showingCommand()) return eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS_END);
      let fileName = 'data-' + new Date().getTime();
      setLoaderText(gettext('Downloading results...'));
      await rsu.current.saveBinaryResultsToFile(fileName, rowPos, colPos, (p)=>{
        setLoaderText(gettext('Downloading results(%s)...', p));
      });
      setLoaderText('');
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SET_LIMIT, async (limit)=>{
      const utils = rsu.current;
      const viewData = !utils.queryToolCtx.params.is_query_tool;
      setLoaderText(gettext('Setting the limit on the result...'));
      const transId = utils.transId;
      const applyLimit = ()=>utils.transId === transId && utils.setLimit(limit);
      const pending = pendingLimit.current?.then(applyLimit, applyLimit) ?? applyLimit();
      pendingLimit.current = pending;
      try {
        await pending;
        if (pendingLimit.current !== pending) return;
        pendingLimit.current = null;
        setLoaderText('');
        // Only View Data may refresh. The editor can contain arbitrary SQL,
        // including after promotion while the limit request was in flight.
        if (viewData && !utils.queryToolCtx.params.is_query_tool) {
          eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION);
        }
      } catch(err) {
        if (pendingLimit.current !== pending) return;
        pendingLimit.current = null;
        eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, err, {
          checkTransaction: true,
        });
        setLoaderText('');
      }
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_REMOVE_FILTER, async ()=>{
      if (showingCommand()) return;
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
      if (showingCommand()) return;
      if(selectAll) {
        setAllRowsSelect('PAGE');
      } else {
        setAllRowsSelect('NONE');
      }
      setSelectedColumns(new Set());
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.ALL_ROWS_SELECTED, ()=>{
      if (showingCommand()) return;
      setAllRowsSelect('ALL');
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.CLEAR_ROWS_SELECTED, ()=>{
      if (showingCommand()) return;
      setSelectedRows(new Set());
      setAllRowsSelect('NONE');
    });
  }, []);

  useEffect(()=>{
    const deregExec = eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_START, executionStartCallback);
    return ()=>{
      deregExec();
    };
  }, [dataChangeStore, dataOutputQuery, queryToolCtx.params.is_query_tool]);

  useEffect(()=>{
    fireRowsColsCellChanged();
    setAllRowsSelect('NONE');
  }, [selectedRows.size, selectedColumns.size]);

  useEffect(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.ALL_ROWS_SELECTED_STATUS, allRowsSelect);
  }, [allRowsSelect]);

  useEffect(()=>{
    if (rsu.current.transId !== queryToolCtx.params.trans_id && rsu.current.manifest) clearOutput();
    rsu.current.transId = queryToolCtx.params.trans_id;
    const utils = rsu.current;
    return ()=>{
      pendingLimit.current = null;
      queuedExecution.current = null;
      utils.requestId++;
      utils.executionCount++;
    };
  }, [queryToolCtx.params.trans_id]);

  useEffect(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.RESET_GRAPH_VISUALISER, command ? [] : columns, resultParams(rsu.current.manifest));
  }, [columns, command]);

  const fetchWindow = async (fromRownum, toRownum, callback)=>{
    if (showingCommand() || saving.current) return;
    if (executing.current && rsu.current.manifest) return;
    let res = [];
    let newRows;
    let stale = false;
    const request = ++rsu.current.requestId;
    setLoaderText(gettext('Fetching rows...'));
    try {
      res = await rsu.current.getWindowRows(fromRownum, toRownum, request);
      if(!res) {
        /* A newer result owns the grid and its loader, so leave both alone */
        stale = true;
        return;
      }
      resetSelectionAndChanges();
      selectedCell.current = [];
      selectedRange.current = null;
      newRows = withSavedChanges(rsu.current.processRows(res.data.data.result, columns), rsu.current.manifest?.active, fromRownum);
      savedRows.current = newRows;
      setRows([...newRows]);
      setQueryData((prev)=>({
        ...prev,
        pagination: res.data.data.pagination,
        rows_fetched_to: res.data.data.rows_fetched_to!=0 ? res.data.data.rows_fetched_to : prev.rows_fetched_to,
      }));
    } catch (e) {
      if (request !== rsu.current.requestId) {
        stale = true;
        return;
      }
      const utils = rsu.current;
      if (utils.manifest && e.response?.status === 410) {
        if (hasUnsaved()) markExpired(utils.manifest.active);
        else clearOutput();
        pgAdmin.Browser.notifier.errorText(gettext('Result expired. Run the script again.'));
        return;
      }
      const options = {checkTransaction: true};
      if (utils.canRefreshQuery()) {
        const execution = utils.executionCount;
        options.connectionLostCallback = ()=>{
          if (execution === utils.executionCount && utils.canRefreshQuery()) {
            eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, utils.query, {external: false, reconnect: true});
          }
        };
      }
      eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, e, options);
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
      if (showingCommand()) return;
      const impl = ()=> {
        if (pageDataOutOfSync.current && rsu.current.canRefreshQuery()) {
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
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TOTAL_ROWS_COUNT, command ? command.rows_affected : queryData?.rows_affected);
  }, [command, queryData?.rows_affected]);

  const warnSaveDataClose = ()=>{
    // No changes.
    if(!hasUnsaved() || !queryToolCtx.preferences?.sqleditor.prompt_save_data_changes) {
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
          // A cancelled or failed save must leave even a single grid open.
          if (!await saveAll()) return queryToolCtx.keepTabInCloseBatch();
          eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_SAVE_TEXT_CLOSE);
        }}
      />
    ), {id: modalId, onClose: ()=>queryToolCtx.keepTabInCloseBatch()});
  };
  useEffect(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.DATAGRID_CHANGED, isDirty(dataChangeStore), dataChangeStore);

    eventBus.registerListener(QUERY_TOOL_EVENTS.WARN_SAVE_DATA_CLOSE, warnSaveDataClose);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.WARN_SAVE_DATA_CLOSE, warnSaveDataClose);
    };
  }, [dataChangeStore]);

  // Saves the changes of one result set, shown or not. Resolves to the rows as
  // saved, or to null if they were not. title says which one it is, if hidden.
  const saveWindow = async (win, title)=>{
    const {changes, clientPK} = win;
    const utils = rsu.current;
    const execution = utils.executionCount;
    const executionId = utils.manifest?.id;
    const isCurrent = ()=>execution === utils.executionCount && executionId === utils.manifest?.id;
    // Commands before a single grid also prevent a safe refresh.
    const scoped = !utils.canRefreshQuery();
    const showError = (msg)=>{
      pgAdmin.Browser.notifier.errorText(title ? gettext('%s: %s', title, msg) : msg, 20000);
    };
    if (!win.queryData?.can_edit) {
      showError(gettext('This result can no longer be saved. Copy the values that you need, then run the script again.'));
      return null;
    }
    utils.historyQuerySource = QuerySources.SAVE_DATA;
    setLoaderText(gettext('Saving data...'));
    try {
      /* Convert the added info to actual rows */
      let added = {...changes.added};
      /* Strip read-only columns (expression/alias columns in Query Tool)
       * from the new-row payload so the backend doesn't try to INSERT
       * them into the base table. Issue #9939. */
      let nonEditableKeys = new Set(
        win.columns.filter((c)=>c.can_edit === false).map((c)=>c.key)
      );
      Object.keys(added).forEach((rowKey)=>{
        let rowData = _.find(win.rows, (r)=>r[clientPK]==rowKey);
        added[rowKey].data = _.omitBy(
          rowData, (_v, k)=>nonEditableKeys.has(k)
        );
      });
      const response = await utils.saveData({
        ...(scoped ? {execution_id: executionId, result_index: win.index} : {}),
        updated: changes.updated,
        deleted: changes.deleted,
        delete_all: changes.delete_all,
        added_index: changes.added_index,
        added: added,
        columns: win.columns,
      });
      // A late save must not modify the replacement result or its overlay.
      if (!response || !isCurrent()) return null;
      const respData = response.data;

      try {
        respData.data.query_results.forEach((r)=>{
          eventBus.fireEvent(QUERY_TOOL_EVENTS.PUSH_HISTORY, {
            'status': r.status,
            'start_time': utils.startTime,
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
        showError(respData.data.result);
        // If the transaction is not idle, notify the user that previous queries are not rolled back,
        // only the failed save queries.
        if (respData.data.transaction_status != CONNECTION_STATUS.TRANSACTION_STATUS_IDLE) {
          pgAdmin.Browser.notifier.info(gettext('Saving data changes was rolled back but the current transaction is ' +
                                'still active; previous queries are unaffected.'));
        }
        return null;
      }

      const savedRows = applySave(win.rows, changes, respData.data.query_results, clientPK);
      if (!scoped) {
        pageDataOutOfSync.current = true;
      } else {
        // The script must not run again to show the saved values.
        const saves = savedChanges.current;
        if (!saves.has(win.index)) saves.set(win.index, new SavedChanges());
        saves.get(win.index).add(changes, savedRows, Object.keys(win.queryData.primary_keys), clientPK, win.queryData.pagination?.rows_from || 1);
      }
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_CONNECTION_STATUS, respData.data.transaction_status);
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SET_MESSAGE, '');
      lastSaveStatus.current = respData.data.transaction_status;
      return savedRows;
    } catch (error) {
      if (!isCurrent()) return null;
      pageDataOutOfSync.current = false;
      if (scoped && error.response?.status === 410) {
        markExpired(win.index);
        showError(gettext('Result expired, so its changes cannot be saved. Copy the values that you need, then run the script again.'));
      } else {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error, {
          checkTransaction: true,
        });
      }
      return null;
    } finally {
      if (isCurrent()) setLoaderText(null);
    }
  };

  // Saves the given result sets in turn. Stops at the first that fails, and
  // resolves to whether all were saved.
  const saveWindows = async (windowList)=>{
    if (saving.current) return false;
    let releaseSave;
    saving.current = new Promise(resolve=>{ releaseSave = resolve; });
    const utils = rsu.current;
    // A pending tab or page fetch must not replace the grid being saved.
    if (windowList.length) utils.requestId++;
    const execution = utils.executionCount;
    try {
      for (const win of windowList) {
        const isShown = win.index === utils.manifest?.active;
        const position = utils.manifest?.sets.findIndex(item=>item.index === win.index);
        const saved = await saveWindow(win, isShown ? null : gettext('Result %s', position + 1));
        if (!saved) return false;
        // Another query ran in the meantime, so the rows are no longer shown.
        if (execution !== utils.executionCount) return false;
        if (isShown) {
          savedRows.current = saved;
          setRows(saved);
          resetSelectionAndChanges();
        } else {
          drafts.current.delete(win.index);
          keepWindow({...win, rows: saved, savedRows: saved, changes: {}, selectedRows: new Set()});
        }
      }
    } finally {
      saving.current = null;
      releaseSave();
    }
    if (windowList.length) {
      pgAdmin.Browser.notifier.success(gettext('Data saved successfully.'));
      if(lastSaveStatus.current > CONNECTION_STATUS.TRANSACTION_STATUS_IDLE) {
        pgAdmin.Browser.notifier.info(gettext('Auto-commit is off. You still need to commit changes to the database.'));
      }
    }
    return true;
  };

  const triggerSaveData = useLatestFunc(async ()=>{
    if (showingCommand() || !queryData?.can_edit || !isDirty(dataChangeStore)) return;
    await saveWindows([currentWindow()]);
  });

  const saveAll = useLatestFunc(()=>{
    const unsaved = [...drafts.current.values()];
    if (isDirty(dataChangeStore)) unsaved.push(currentWindow());
    return saveWindows(_.sortBy(unsaved, 'index'));
  });

  const discardAll = useLatestFunc(()=>{
    if (isDirty(dataChangeStore)) {
      setRows(savedRows.current);
      resetSelectionAndChanges();
    }
    const unsaved = [...drafts.current.values()];
    drafts.current.clear();
    unsaved.forEach(win=>keepWindow({...win, rows: win.savedRows, changes: {}, selectedRows: new Set()}));
  });

  // Asks what to do with the unsaved changes of all the result sets of a
  // script. Resolves to whether to go on.
  const confirmUnsaved = useLatestFunc(async ()=>{
    if (!rsu.current.manifest?.multiple || !hasUnsaved()) return true;
    return new Promise((resolve)=>{
      queryToolCtx.modal.showModal(gettext('Save data changes?'), (closeModal)=>(
        <ConfirmSaveContent
          closeModal={closeModal}
          text={gettext('The data of one or more results has changed. Do you want to save changes?')}
          onDontSave={()=>{
            discardAll();
            resolve(true);
          }}
          onSave={async ()=>resolve(await saveAll())}
        />
      ), {onClose: ()=>resolve(false)});
    });
  });

  useEffect(()=>{
    const confirmRef = queryToolCtx.confirmUnsavedRef;
    if (!confirmRef) return;
    confirmRef.current = confirmUnsaved;
    return ()=>{
      confirmRef.current = null;
    };
  }, []);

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
    if (showingCommand()) return;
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
    if (showingCommand()) return;
    if(!queryData?.can_edit || saving.current) {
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
      if (showingCommand()) return;
      if(!queryData?.can_insert || saving.current) {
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
      if (showingCommand()) return;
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
    if (showingCommand()) return;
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
    if (showingCommand()) return;
    if (!queryData?.can_edit || saving.current) return;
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
      if (showingCommand()) return;
      layoutDocker.openTab({
        id: PANELS.GRAPH_VISUALISER,
        title: gettext('Graph Visualiser'),
        content: <GraphVisualiser initColumns={columns} initParams={resultParams(rsu.current.manifest)} />,
        closable: true,
      }, PANELS.MESSAGES, 'after-tab', true);
    };

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_GRAPH_VISUALISER, showGraphVisualiser);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.TRIGGER_GRAPH_VISUALISER, showGraphVisualiser);
    };
  }, [columns]);

  const rowKeyGetter = React.useCallback((row)=>row[rsu.current.clientPK]);
  const unsavedResults = [...drafts.current.keys()];
  if (isDirty(dataChangeStore)) unsavedResults.push(manifest?.active);
  return (
    <StyledBox ref={containerRef} tabIndex="0">
      <Loader message={loaderText} />
      <ResultSetTabs manifest={manifest} onSelect={selectResult} readOnly={!queryData?.can_edit}
        rowsTruncated={queryData?.rows_truncated} unsaved={unsavedResults} />
      {!command && !queryData && !loaderText &&
        <EmptyPanelMessage text={gettext('No data output. Execute a query to get output.')}/>
      }
      {queryData && <Box sx={{display: command ? 'none' : 'contents'}}>
        <ResultSetToolbar containerRef={containerRef} query={dataOutputQuery}
          canEdit={queryData.can_edit} canInsert={queryData.can_insert} totalRowCount={queryData?.rows_affected}
          pagination={queryData?.pagination ?? {}} allRowsSelect={allRowsSelect}
        />
        <Box
          sx={{
            flexGrow: '1',
            minHeight: '0'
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
      </Box>}
    </StyledBox>
  );
}
