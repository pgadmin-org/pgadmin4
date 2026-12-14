/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import React, {useContext, useCallback, useEffect, useState} from 'react';
import { styled } from '@mui/material/styles';
import { Box } from '@mui/material';
import { PgButtonGroup, PgIconButton } from '../../../../../../static/js/components/Buttons';
import FolderRoundedIcon from '@mui/icons-material/FolderRounded';
import KeyboardArrowDownIcon from '@mui/icons-material/KeyboardArrowDown';
import SaveRoundedIcon from '@mui/icons-material/SaveRounded';
import StopRoundedIcon from '@mui/icons-material/StopRounded';
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded';
import { FilterIcon, CommitIcon, RollbackIcon, ExecuteQueryIcon } from '../../../../../../static/js/components/ExternalIcon';
import EditRoundedIcon from '@mui/icons-material/EditRounded';
import AssessmentRoundedIcon from '@mui/icons-material/AssessmentRounded';
import ExplicitRoundedIcon from '@mui/icons-material/ExplicitRounded';
import FormatListNumberedRoundedIcon from '@mui/icons-material/FormatListNumberedRounded';
import HelpIcon from '@mui/icons-material/HelpRounded';
import {QUERY_TOOL_EVENTS, CONNECTION_STATUS, MODAL_DIALOGS} from '../QueryToolConstants';
import { QueryToolConnectionContext, QueryToolContext, QueryToolEventsContext } from '../QueryToolComponent';
import { PgMenu, PgMenuDivider, PgMenuItem, usePgMenuGroup, PgSubMenu} from '../../../../../../static/js/components/Menu';
import gettext from 'sources/gettext';
import { useKeyboardShortcuts } from '../../../../../../static/js/custom_hooks';
import url_for from 'sources/url_for';
import _ from 'lodash';
import { InputSelectNonSearch } from '../../../../../../static/js/components/FormComponents';
import PropTypes from 'prop-types';
import CustomPropTypes from '../../../../../../static/js/custom_prop_types';
import ConfirmTransactionContent from '../dialogs/ConfirmTransactionContent';
import { LayoutDocker } from '../../../../../../static/js/helpers/Layout';
import CloseRunningDialog from '../dialogs/CloseRunningDialog';
import { useApplicationState } from '../../../../../../settings/static/ApplicationStateProvider';

const StyledBox = styled(Box)(({theme}) => ({
  padding: '2px 4px',
  display: 'flex',
  alignItems: 'center',
  gap: '4px',
  backgroundColor: theme.otherVars.editorToolbarBg,
  flexWrap: 'wrap',
  ...theme.mixins.panelBorder.bottom,
}));

function changeQueryExecutionSettings(type, api, transId, value) {
  let url = url_for(`sqleditor.${type}`, {
    'trans_id': transId,
  });
  return api.post(url, JSON.stringify(value)).then((res)=>{
    // The server answers 200 with status false when it cannot check the
    // transaction or connection, in which case nothing was changed.
    if(res?.data?.data?.status === false) {
      throw new Error(res.data.data.result || gettext('Failed to change the execute option.'));
    }
    return res;
  });
}

// Execute options that also live on the server side transaction object, so
// they must be sent to the server when changed.
const EXECUTION_OPTIONS = ['auto_commit', 'auto_rollback', 'server_cursor'];

// Buttons kept disabled whilst restored execute options are being sent to the
// server, so that nothing runs with the preference values instead.
const BUTTONS_GATED_BY_EXEC_OPTIONS = ['execute', 'execute-options', 'explain', 'explain_analyse'];

// Check menu options that are saved and restored with the tab's state.
export const RESTORABLE_TOOLBAR_OPTIONS = [
  ...EXECUTION_OPTIONS,
  'open_in_new_tab',
  'explain_verbose', 'explain_costs', 'explain_buffers', 'explain_timing',
  'explain_summary', 'explain_settings', 'explain_wal', 'explain_generic_plan',
  'explain_memory', 'explain_io', 'explain_serialize_text', 'explain_serialize_binary',
];

// Keep only the known options with boolean values from saved tab state.
export function getRestorableToolbarOptions(options) {
  return _.pickBy(_.pick(options ?? {}, RESTORABLE_TOOLBAR_OPTIONS), _.isBoolean);
}

// The execute options whose restored value differs from the current one.
export function getChangedExecutionOptions(restored, current) {
  return _.pickBy(_.pick(restored, EXECUTION_OPTIONS),
    (val, key)=>val !== Boolean(current?.[key]));
}

export function MainToolBar({containerRef, onFilterClick, onManageMacros, onAddToMacros}) {
  const eventBus = useContext(QueryToolEventsContext);
  const queryToolCtx = useContext(QueryToolContext);
  /* A connection change replaces the transaction, so callbacks that outlive
     a render read the current context from here rather than capturing it. */
  const queryToolCtxRef = React.useRef(queryToolCtx);
  React.useLayoutEffect(()=>{
    queryToolCtxRef.current = queryToolCtx;
  }, [queryToolCtx]);
  const queryToolConnCtx = useContext(QueryToolConnectionContext);
  const supportsExplainIO = queryToolConnCtx.serverVersion >= 190000;
  const modalId = MODAL_DIALOGS.QT_CONFIRMATIONS;

  const [highlightFilter, setHighlightFilter] = useState(false);
  const [limit, setLimit] = useState('-1');
  const [buttonsDisabled, setButtonsDisabled] = useState({
    'save': true,
    'cancel': true,
    'save-data': true,
    'delete-rows': true,
    'commit': true,
    'rollback': true,
    'filter': true,
    'limit': false,
    'execute-options': !queryToolCtx.params.is_query_tool,
  });
  const {openMenuName, toggleMenu, onMenuClose} = usePgMenuGroup();
  const [checkedMenuItems, setCheckedMenuItems] = React.useState({});
  const checkedMenuItemsRef = React.useRef(checkedMenuItems);
  // Restored execute options waiting for the connection to be established.
  const [pendingExecOptions, setPendingExecOptions] = useState(null);
  // The number of restored execute options still being sent to the server.
  const [applyingExecOptions, setApplyingExecOptions] = useState(0);
  /* Each execute option request rewrites the whole transaction object kept in
     the session, so they are sent one at a time, chained on this promise, so
     that a later request cannot overwrite an earlier one's change. */
  const execOptionsQueueRef = React.useRef(Promise.resolve());
  // Whether an execute option changed from the menu is still being sent.
  const [changingExecOption, setChangingExecOption] = useState(false);
  const changingExecOptionRef = React.useRef(false);
  const {isSaveToolDataEnabled} = useApplicationState() ?? {};
  /* Menu button refs */
  const saveAsMenuRef = React.useRef(null);
  const openInNewTabMenuRef = React.useRef(null);
  const editMenuRef = React.useRef(null);
  const autoCommitMenuRef = React.useRef(null);
  const explainMenuRef = React.useRef(null);
  const macrosMenuRef = React.useRef(null);
  const filterMenuRef = React.useRef(null);

  const queryToolPref = queryToolCtx.preferences.sqleditor;
  const editorPref = queryToolCtx.preferences.editor;
  const setDisableButton = useCallback((name, disable=true)=>{
    setButtonsDisabled((prev)=>({...prev, [name]: disable}));
  }, []);
  /* Kept separate from buttonsDisabled, which the execution events set
     directly, so that nothing else can enable these buttons early and the
     gate always lifts once the requests have settled. Pending options count
     only once connected, as they are sent in the effect after that render;
     before then Execute is what re-makes a failed connection. */
  const execOptionsGated = applyingExecOptions > 0
    || (!_.isEmpty(pendingExecOptions) && Boolean(queryToolConnCtx.connected));
  const isButtonDisabled = (name)=>(buttonsDisabled[name]
    || (execOptionsGated && BUTTONS_GATED_BY_EXEC_OPTIONS.includes(name)));

  const executeCursor = useCallback(()=>{
    if(!queryToolCtx.preferences.sqleditor.underline_query_cursor && queryToolCtx.preferences.sqleditor.underlined_query_execute_warning){
      eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTE_CURSOR_WARNING);
    } else {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION, null, '', true);
    }
  }, [queryToolCtx.preferences.sqleditor]);
  const executeScript = useCallback(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION);
  }, []);
  const cancelQuery = useCallback(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_STOP_EXECUTION);
  }, []);

  const explain = useCallback((analyze=false)=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION, {
      format: 'json',
      analyze: analyze,
      verbose: Boolean(checkedMenuItems['explain_verbose']),
      costs: Boolean(checkedMenuItems['explain_costs']),
      buffers: analyze ? Boolean(checkedMenuItems['explain_buffers']) : false,
      timing: analyze ? Boolean(checkedMenuItems['explain_timing']) : false,
      summary: Boolean(checkedMenuItems['explain_summary']),
      settings: Boolean(checkedMenuItems['explain_settings']),
      wal: analyze ? Boolean(checkedMenuItems['explain_wal']) : false,
      generic_plan: analyze ? false: Boolean(checkedMenuItems['explain_generic_plan']),
      memory: Boolean(checkedMenuItems['explain_memory']),
      io: analyze && supportsExplainIO && Boolean(checkedMenuItems['explain_io']),
      serialize_binary: analyze ? Boolean(checkedMenuItems['explain_serialize_binary']) : false,
      serialize_text: analyze ? Boolean(checkedMenuItems['explain_serialize_text']) : false,
    });
  }, [checkedMenuItems, supportsExplainIO]);

  const explainAnalyse = useCallback(()=>{
    explain(true);
  }, [explain]);

  const sendExecOption = useCallback((option, value)=>{
    // Start from the queue so that a synchronous failure is handled too.
    // Read the context when the request is sent, as it may be queued.
    const request = execOptionsQueueRef.current
      .then(()=>{
        const {api, params} = queryToolCtxRef.current;
        return changeQueryExecutionSettings(option, api, params.trans_id, value);
      });
    execOptionsQueueRef.current = request.catch(()=>{/* handled by the caller */});
    return request;
  }, []);

  const checkMenuClick = useCallback((e)=>{
    if(EXECUTION_OPTIONS.includes(e.value)) {
      if(changingExecOptionRef.current) {
        return;
      }
      const option = e.value;
      const oldVal = Boolean(checkedMenuItemsRef.current[option]);
      const newVal = !oldVal;
      const setOption = (val)=>{
        setCheckedMenuItems((prev)=>({...prev, [option]: val}));
        if(option === 'server_cursor') {
          queryToolCtxRef.current.updateServerCursor({server_cursor: val});
        }
      };
      changingExecOptionRef.current = true;
      setChangingExecOption(true);
      setOption(newVal);
      sendExecOption(option, newVal)
        .catch((error)=>{
          setOption(oldVal);
          // Save the reverted value so the tab state matches the server.
          if(isSaveToolDataEnabled?.('sqleditor')) {
            eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA);
          }
          eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error, {
            checkTransaction: true,
          });
        })
        .finally(()=>{
          changingExecOptionRef.current = false;
          setChangingExecOption(false);
        });
      if(isSaveToolDataEnabled?.('sqleditor')) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA);
      }
      return;
    }
    setCheckedMenuItems((prev)=>{
      let newVal = !prev[e.value];
      let otherVars = {};
      if (e.value === 'explain_serialize_binary' && newVal) {
        otherVars = { 'explain_serialize_text': false };
      } else if (e.value === 'explain_serialize_text' && newVal) {
        otherVars = { 'explain_serialize_binary': false };
      }

      return {
        ...prev,
        [e.value]: newVal,
        ...otherVars,
      };
    });
    if(isSaveToolDataEnabled?.('sqleditor')) {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA);
    }
  }, []);

  useEffect(()=>{
    checkedMenuItemsRef.current = checkedMenuItems;
    if(queryToolCtx.toolbarOptionsRef) {
      queryToolCtx.toolbarOptionsRef.current = checkedMenuItems;
    }
  }, [checkedMenuItems]);

  useEffect(()=>{
    const restoreToolbarOptions = (options)=>{
      let restored = getRestorableToolbarOptions(options);
      // Setting execute options on a View/Edit Data transaction would
      // promote it to a Query Tool, so only restore them for a Query Tool.
      if(!queryToolCtx.params.is_query_tool) {
        restored = _.omit(restored, EXECUTION_OPTIONS);
      }
      const changedExecOptions = getChangedExecutionOptions(restored, checkedMenuItemsRef.current);
      if(!_.isEmpty(changedExecOptions)) {
        if('server_cursor' in changedExecOptions) {
          queryToolCtx.updateServerCursor({server_cursor: changedExecOptions.server_cursor});
        }
        setPendingExecOptions((prev)=>({...prev, ...changedExecOptions}));
      }
      setCheckedMenuItems((prev)=>({...prev, ...restored}));
    };
    eventBus.registerListener(QUERY_TOOL_EVENTS.RESTORE_TOOLBAR_OPTIONS, restoreToolbarOptions);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.RESTORE_TOOLBAR_OPTIONS, restoreToolbarOptions);
    };
  }, []);

  useEffect(()=>{
    /* The transaction is created with the preference values, so restored
       execute options can only be applied once it exists. */
    if(_.isEmpty(pendingExecOptions) || !queryToolConnCtx.connected) {
      return;
    }
    setPendingExecOptions(null);
    const options = Object.entries(pendingExecOptions);
    setApplyingExecOptions((prev)=>prev + options.length);
    options.forEach(([option, value])=>{
      sendExecOption(option, value)
        .catch((error)=>{
          setCheckedMenuItems((prev)=>({...prev, [option]: !value}));
          if(option === 'server_cursor') {
            queryToolCtx.updateServerCursor({server_cursor: !value});
          }
          // Save the reverted value so it is not restored again next time.
          if(isSaveToolDataEnabled?.('sqleditor')) {
            eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA);
          }
          eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, error, {
            checkTransaction: true,
          });
        })
        .finally(()=>{
          setApplyingExecOptions((prev)=>prev - 1);
        });
    });
  }, [pendingExecOptions, queryToolConnCtx.connected]);

  const openFile = useCallback(()=>{
    confirmDiscard(()=>{
      eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_LOAD_FILE, Boolean(checkedMenuItems['open_in_new_tab']));
    }, true);
  }, [buttonsDisabled['save'], checkedMenuItems]);

  const saveFile = useCallback((saveAs=false)=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_FILE, saveAs);
  }, []);

  useEffect(()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_START, ()=>{
      setDisableButton('execute', true);
      setDisableButton('cancel', false);
      setDisableButton('explain', true);
      setDisableButton('explain_analyse', true);
      setDisableButton('limit', true);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_END, ()=>{
      setDisableButton('execute', false);
      setDisableButton('cancel', true);
      setDisableButton('explain', false);
      setDisableButton('explain_analyse', false);
      setDisableButton('limit', false);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS, ()=>{
      setDisableButton('execute', true);
      setDisableButton('explain', true);
      setDisableButton('explain_analyse', true);
      setDisableButton('limit', true);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS_END, ()=>{
      setDisableButton('execute', false);
      setDisableButton('explain', false);
      setDisableButton('explain_analyse', false);
      setDisableButton('limit', false);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.QUERY_CHANGED, (isDirty)=>{
      setDisableButton('save', !isDirty);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.LOAD_FILE_DONE, ()=>{
      setDisableButton('save', true);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, (_fileName, success, isDirty)=>{
      if(success) {
        setDisableButton('save', !isDirty);
      }
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.DATAGRID_CHANGED, (isDirty)=>{
      setDisableButton('save-data', !isDirty);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.SELECTED_ROWS_COLS_CELL_CHANGED, (rows)=>{
      setDisableButton('delete-rows', !rows);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.SET_FILTER_INFO, (canFilter, filterApplied)=>{
      setDisableButton('filter', !canFilter);
      setHighlightFilter(filterApplied);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.SET_LIMIT_VALUE, (l)=>{
      setLimit(l);
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.PROMOTE_TO_QUERY_TOOL, ()=>{
      setDisableButton('filter', true);
      setHighlightFilter(false);
      setDisableButton('limit', true);

      setDisableButton('execute', false);
      setDisableButton('execute-options', false);
    });


  }, []);

  useEffect(()=>{
    setDisableButton('execute', queryToolConnCtx.obtainingConn);
    setDisableButton('explain', queryToolConnCtx.obtainingConn);
    setDisableButton('explain_analyse', queryToolConnCtx.obtainingConn);
  }, [queryToolConnCtx.obtainingConn]);

  const isInTxn = ()=>(queryToolConnCtx.connectionStatus == CONNECTION_STATUS.TRANSACTION_STATUS_INTRANS
    || queryToolConnCtx.connectionStatus == CONNECTION_STATUS.TRANSACTION_STATUS_INERROR);

  const onExecutionDone = ()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTION_END, (success)=>{
      if(success) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.FORCE_CLOSE_PANEL);
      } else {
        queryToolCtx.keepTabInCloseBatch();
      }
    }, true);
  };
  const warnTxnClose = ()=>{
    if(!isInTxn() || !queryToolCtx.preferences?.sqleditor.prompt_commit_transaction) {
      /* This will show Close query tool dialog if there is any query running and transaction is active i.e queryToolConnCtx.connectionStatus is 1 */
      if(queryToolConnCtx.connectionStatus==CONNECTION_STATUS.TRANSACTION_STATUS_ACTIVE){
        queryToolCtx.modal.showModal(gettext('Close query tool?'), (closeModal)=>(
          <CloseRunningDialog
            closeModal={closeModal}
            text={gettext('There is an active query running currently. Are you sure you want to close?')}
            onYes={()=>{
              eventBus.fireEvent(QUERY_TOOL_EVENTS.FORCE_CLOSE_PANEL);
            }}
          />
        ), {id: modalId, onClose: ()=>queryToolCtx.keepTabInCloseBatch()});
        return;
      } else {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.FORCE_CLOSE_PANEL);
        return;
      }
    }
    let _confirm_msg = gettext('The current transaction is not committed to the database. '
        +'Do you want to commit or rollback the transaction?');
    if (queryToolCtx.server_cursor) {
      _confirm_msg = gettext('The query was executed with a server-side cursor, '
        + 'which runs within a transaction.') + _confirm_msg;
    }

    queryToolCtx.modal.showModal(gettext('Commit transaction?'), (closeModal)=>(
      <ConfirmTransactionContent
        closeModal={closeModal}
        text={_confirm_msg}
        onRollback={()=>{
          onExecutionDone();
          onRollbackClick();
        }}
        onCommit={()=>{
          onExecutionDone();
          onCommitClick();
        }}
      />
    ), {id: modalId, onClose: ()=>queryToolCtx.keepTabInCloseBatch()});
  };
  useEffect(()=>{
    if(isInTxn()) {
      setDisableButton('commit', queryToolCtx.params.server_cursor && !queryToolCtx.params.is_query_tool);
      setDisableButton('rollback', queryToolCtx.params.server_cursor && !queryToolCtx.params.is_query_tool);
      setDisableButton('execute-options', true);
    } else {
      setDisableButton('commit', true);
      setDisableButton('rollback', true);
      setDisableButton('execute-options', !queryToolCtx.params.is_query_tool);
    }
    eventBus.registerListener(QUERY_TOOL_EVENTS.WARN_TXN_CLOSE, warnTxnClose);
    return ()=>{
      eventBus.deregisterListener(QUERY_TOOL_EVENTS.WARN_TXN_CLOSE, warnTxnClose);
    };
  }, [queryToolConnCtx.connectionStatus]);

  const onCommitClick=()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, 'COMMIT;', {external: true});
  };
  const onRollbackClick=()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, 'ROLLBACK;', {external: true});
  };
  const executeMacro = (m)=>{
    /* Macros run through the same transaction, so they must wait for the
       restored execute options too. */
    if(execOptionsGated) return;
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION, null, m.sql);
  };
  const onLimitChange=(e)=>{
    setLimit(e.target.value);
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SET_LIMIT,e.target.value);
  };
  const toggleCase=()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_TOGGLE_CASE);
  };
  const clearQuery=()=>{
    confirmDiscard(()=>{
      eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, '');
    });
  };
  const onHelpClick=()=>{
    let url = url_for('help.static', {'filename': queryToolCtx.params.is_query_tool ? 'query_tool.html' : 'editgrid.html'});
    window.open(url, 'pgadmin_help');
  };
  const confirmDiscard=(callback, checkSaved=false)=>{
    if(checkSaved && buttonsDisabled['save']) {
      /* No need to check  */
      callback();
      return;
    }
    queryToolCtx.modal.confirm(
      gettext('Unsaved changes'),
      gettext('Are you sure you wish to discard the current changes?'),
      function() {
        callback();
      },
      function() {
        return true;
      }
    );
  };

  const executeCmd = (cmd)=>eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_EXEC_CMD, cmd);

  useEffect(()=>{
    if(queryToolPref) {
      /* Get the prefs first time */
      if(_.isUndefined(checkedMenuItems.auto_commit)) {
        setCheckedMenuItems({
          auto_commit: queryToolPref.auto_commit,
          auto_rollback: queryToolPref.auto_rollback,
          explain_verbose: queryToolPref.explain_verbose,
          explain_costs: queryToolPref.explain_costs,
          explain_buffers: queryToolPref.explain_buffers,
          explain_timing: queryToolPref.explain_timing,
          explain_summary: queryToolPref.explain_summary,
          explain_settings: queryToolPref.explain_settings,
          explain_wal: queryToolPref.explain_wal,
          explain_generic_plan: queryToolPref.explain_generic_plan,
          explain_memory: queryToolPref.explain_memory,
          open_in_new_tab: queryToolPref.open_in_new_tab,
          server_cursor: queryToolPref.server_cursor,
        });
      }
    }
  }, [queryToolPref]);

  /* Button shortcuts */
  useKeyboardShortcuts([
    {
      shortcut: queryToolPref.btn_open_file,
      options: {
        callback: ()=>{openFile();}
      }
    },
    {
      shortcut: queryToolPref.btn_save_file,
      options: {
        callback: ()=>{!buttonsDisabled['save']&&saveFile(false);}
      }
    },
    {
      shortcut: queryToolPref.btn_edit_options,
      options: {
        callback: ()=>{queryToolCtx.params.is_query_tool&&toggleMenu({
          currentTarget: {name: 'menu-edit'}
        });}
      }
    },
    {
      shortcut: queryToolPref.btn_filter_dialog,
      options: {
        callback: ()=>{!buttonsDisabled['filter']&&onFilterClick();}
      }
    },
    {
      shortcut: queryToolPref.btn_filter_options,
      options: {
        callback: ()=>{!buttonsDisabled['filter']&&toggleMenu({
          currentTarget: {name: 'menu-filter'}
        });}
      }
    },
    {
      shortcut: queryToolPref.btn_cancel_query,
      options: {
        callback: ()=>{!buttonsDisabled['cancel']&&cancelQuery();}
      }
    },
    {
      shortcut: queryToolPref.btn_execute_options,
      options: {
        callback: ()=>{!isButtonDisabled('execute-options')&&toggleMenu({
          currentTarget: {name: 'menu-autocommit'}
        });}
      }
    },
    {
      shortcut: queryToolPref.execute_script,
      options: {
        callback: ()=>{!isButtonDisabled('execute')&&executeScript();}
      }
    },
    {
      shortcut: queryToolPref.execute_cursor,
      options: {
        callback: ()=>{!isButtonDisabled('execute')&&executeCursor();}
      }
    },
    {
      shortcut: queryToolPref.explain_query,
      options: {
        callback: (e)=>{e.preventDefault(); !isButtonDisabled('explain')&&explain();}
      }
    },
    {
      shortcut: queryToolPref.explain_analyze_query,
      options: {
        callback: ()=>{!isButtonDisabled('explain_analyse')&&explainAnalyse();}
      }
    },
    {
      shortcut: queryToolPref.commit_transaction,
      options: {
        callback: ()=>{onCommitClick();}
      }
    },
    {
      shortcut: queryToolPref.rollback_transaction,
      options: {
        callback: ()=>{onRollbackClick();}
      }
    },
    {
      shortcut: queryToolPref.toggle_case,
      options: {
        callback: ()=>{toggleCase();}
      }
    },
    {
      shortcut: queryToolPref.clear_query,
      options: {
        callback: ()=>{clearQuery();}
      }
    },
  ], containerRef);

  /* Macro shortcuts */
  useKeyboardShortcuts(
    queryToolCtx.params?.macros?.map((m)=>{
      return {
        shortcut: {
          ...m,
          'key': {
            'key_code': m.key_code,
            'char': m.key,
          },
        },
        options: {
          callback: ()=>{executeMacro(m);}
        }
      };
    }) || [],
    containerRef
  );

  /* Panel shortcuts */
  useKeyboardShortcuts([
    {
      shortcut: queryToolPref.move_previous,
      options: {
        callback: ()=>{
          LayoutDocker.moveTo('left');
        }
      }
    },
    {
      shortcut: queryToolPref.move_next,
      options: {
        callback: ()=>{
          LayoutDocker.moveTo('right');
        }
      }
    },
    {
      shortcut: queryToolPref.switch_panel,
      options: {
        callback: ()=>{
          LayoutDocker.switchPanel(queryToolCtx.docker);
        }
      }
    },
  ], containerRef);

  return (
    (<>
      <StyledBox>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Open File')} icon={<FolderRoundedIcon />} disabled={!queryToolCtx.params.is_query_tool}
            shortcut={queryToolPref.btn_open_file} onClick={openFile} />
          <PgIconButton title={gettext('Open in a new tab')} icon={<KeyboardArrowDownIcon />} splitButton disabled={!queryToolCtx.params.is_query_tool}
            name="menu-openfileintab" ref={openInNewTabMenuRef} onClick={toggleMenu}
          />
        </PgButtonGroup>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Save File')} icon={<SaveRoundedIcon />}
            shortcut={queryToolPref.btn_save_file} disabled={buttonsDisabled['save'] || !queryToolCtx.params.is_query_tool}
            onClick={()=>{saveFile(false);}} />
          <PgIconButton title={gettext('File')} icon={<KeyboardArrowDownIcon />} splitButton disabled={!queryToolCtx.params.is_query_tool}
            name="menu-saveas" ref={saveAsMenuRef} onClick={toggleMenu}
          />
        </PgButtonGroup>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Edit')} icon={
            <><EditRoundedIcon /><KeyboardArrowDownIcon style={{marginLeft: '-10px'}} /></>}
          disabled={!queryToolCtx.params.is_query_tool} shortcut={queryToolPref.btn_edit_options}
          name="menu-edit" ref={editMenuRef} onClick={toggleMenu}  />
        </PgButtonGroup>
        <PgButtonGroup size="small" >
          <PgIconButton title={gettext('Sort/Filter')} color={highlightFilter ? 'primary' : 'default'} icon={<FilterIcon />}
            onClick={onFilterClick} disabled={buttonsDisabled['filter']} shortcut={queryToolPref.btn_filter_dialog}/>
          <PgIconButton title={gettext('Filter options')} color={highlightFilter ? 'primary' : 'default'} icon={<KeyboardArrowDownIcon />} splitButton
            disabled={buttonsDisabled['filter']} name="menu-filter" ref={filterMenuRef} shortcut={queryToolPref.btn_filter_options}
            onClick={toggleMenu} />
        </PgButtonGroup>
        <InputSelectNonSearch options={[
          {label: gettext('No limit'), value: '-1'},
          {label: gettext('1000 rows'), value: '1000'},
          {label: gettext('500 rows'), value: '500'},
          {label: gettext('100 rows'), value: '100'},
        ]} value={limit} onChange={onLimitChange} disabled={buttonsDisabled['limit'] || queryToolCtx.params.is_query_tool} />
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Cancel query')} icon={<StopRoundedIcon style={{height: 'unset'}} />}
            onClick={cancelQuery} disabled={buttonsDisabled['cancel']} shortcut={queryToolPref.btn_cancel_query} />
          <PgIconButton title={gettext('Execute script')} icon={<PlayArrowRoundedIcon style={{height: 'unset'}} />}
            onClick={executeScript} disabled={isButtonDisabled('execute')} shortcut={queryToolPref.execute_script}/>
          <PgIconButton title={gettext('Execute query')} icon={<ExecuteQueryIcon style={{padding: '2px 5px'}} />}
            onClick={executeCursor} disabled={isButtonDisabled('execute') || !queryToolCtx.params.is_query_tool} shortcut={queryToolPref.execute_cursor}/>
          <PgIconButton title={gettext('Execute options')} icon={<KeyboardArrowDownIcon />} splitButton
            name="menu-autocommit" ref={autoCommitMenuRef} shortcut={queryToolPref.btn_execute_options}
            onClick={toggleMenu} disabled={isButtonDisabled('execute-options')}/>
        </PgButtonGroup>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Explain')} icon={<ExplicitRoundedIcon />}
            onClick={()=>{explain();}} disabled={isButtonDisabled('explain') || !queryToolCtx.params.is_query_tool} shortcut={queryToolPref.explain_query}/>
          <PgIconButton title={gettext('Explain Analyze')} icon={<AssessmentRoundedIcon />}
            onClick={()=>{explainAnalyse();}} disabled={isButtonDisabled('explain_analyse') || !queryToolCtx.params.is_query_tool} shortcut={queryToolPref.explain_analyze_query}/>
          <PgIconButton title={gettext('Explain Settings')} icon={<KeyboardArrowDownIcon />} splitButton
            disabled={!queryToolCtx.params.is_query_tool}
            name="menu-explain" ref={explainMenuRef} onClick={toggleMenu} />
        </PgButtonGroup>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Commit')} icon={<CommitIcon />}
            onClick={onCommitClick} disabled={buttonsDisabled['commit']} shortcut={queryToolPref.commit_transaction}/>
          <PgIconButton title={gettext('Rollback')} icon={<RollbackIcon />}
            onClick={onRollbackClick} disabled={buttonsDisabled['rollback']} shortcut={queryToolPref.rollback_transaction}/>
        </PgButtonGroup>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Macros')} icon={
            <><FormatListNumberedRoundedIcon /><KeyboardArrowDownIcon style={{marginLeft: '-10px'}} /></>}
          disabled={!queryToolCtx.params.is_query_tool || execOptionsGated} name="menu-macros" ref={macrosMenuRef} onClick={toggleMenu} />
        </PgButtonGroup>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('Help')} icon={<HelpIcon />} onClick={onHelpClick} />
        </PgButtonGroup>
      </StyledBox>
      <PgMenu
        anchorRef={openInNewTabMenuRef}
        open={openMenuName=='menu-openfileintab'}
        onClose={onMenuClose}
        label={gettext('Open file Menu')}
      >
        <PgMenuItem hasCheck value="open_in_new_tab" checked={checkedMenuItems['open_in_new_tab']}
          onClick={checkMenuClick}>{gettext('Open in a new tab?')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={saveAsMenuRef}
        open={openMenuName=='menu-saveas'}
        onClose={onMenuClose}
        label={gettext('Save As')}
      >
        <PgMenuItem onClick={()=>{saveFile(true);}}>{gettext('Save As')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={editMenuRef}
        open={openMenuName=='menu-edit'}
        onClose={onMenuClose}
        label={gettext('Edit Menu')}
      >
        <PgMenuItem shortcut={editorPref.find}
          onClick={()=>{eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_FIND_REPLACE, false);}}>{gettext('Find')}</PgMenuItem>
        <PgMenuItem shortcut={editorPref.replace}
          onClick={()=>{eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_FIND_REPLACE, true);}}>{gettext('Replace')}</PgMenuItem>
        <PgMenuItem shortcut={editorPref.goto_line_col}
          onClick={()=>{executeCmd('gotoLineCol');}}>{gettext('Go to Line/Column')}</PgMenuItem>
        <PgMenuDivider />
        <PgMenuItem shortcut={queryToolPref.indent}
          onClick={()=>{executeCmd('indentMore');}}>{gettext('Indent Selection')}</PgMenuItem>
        <PgMenuItem shortcut={queryToolPref.unindent}
          onClick={()=>{executeCmd('indentLess');}}>{gettext('Unindent Selection')}</PgMenuItem>
        <PgMenuItem shortcut={editorPref.comment}
          onClick={()=>{executeCmd('toggleComment');}}>{gettext('Toggle Comment')}</PgMenuItem>
        <PgMenuItem shortcut={queryToolPref.toggle_case}
          onClick={toggleCase}>{gettext('Toggle Case Of Selected Text')}</PgMenuItem>
        <PgMenuItem shortcut={queryToolPref.clear_query}
          onClick={clearQuery}>{gettext('Clear Query')}</PgMenuItem>
        <PgMenuDivider />
        <PgMenuItem shortcut={editorPref.format_sql} onClick={()=>{executeCmd('formatSql');}}>{gettext('Format SQL')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={filterMenuRef}
        open={openMenuName=='menu-filter'}
        onClose={onMenuClose}
        label={gettext('Filter Options Menu')}
      >
        <PgMenuItem onClick={()=>{eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_INCLUDE_EXCLUDE_FILTER, true);}}>{gettext('Filter by Selection')}</PgMenuItem>
        <PgMenuItem onClick={()=>{eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_INCLUDE_EXCLUDE_FILTER, false);}}>{gettext('Exclude by Selection')}</PgMenuItem>
        <PgMenuItem onClick={()=>{eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_REMOVE_FILTER);}}>{gettext('Remove Sort/Filter')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={autoCommitMenuRef}
        open={openMenuName=='menu-autocommit'}
        onClose={onMenuClose}
        label={gettext('Execute Options Menu')}
      >
        <PgMenuItem hasCheck value="auto_commit" checked={checkedMenuItems['auto_commit']}
          disabled={changingExecOption} onClick={checkMenuClick}>{gettext('Auto commit?')}</PgMenuItem>
        <PgMenuItem hasCheck value="auto_rollback" checked={checkedMenuItems['auto_rollback']}
          disabled={changingExecOption} onClick={checkMenuClick}>{gettext('Auto rollback on error?')}</PgMenuItem>
        <PgMenuItem hasCheck value="server_cursor" checked={checkedMenuItems['server_cursor']}
          disabled={changingExecOption} onClick={checkMenuClick}>{gettext('Use server cursor?')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={explainMenuRef}
        open={openMenuName=='menu-explain'}
        onClose={onMenuClose}
        label={gettext('Explain Options Menu')}
      >
        <PgMenuItem hasCheck value="explain_buffers" checked={checkedMenuItems['explain_buffers']}
          onClick={checkMenuClick}>{gettext('Buffers')}</PgMenuItem>
        <PgMenuItem hasCheck value="explain_costs" checked={checkedMenuItems['explain_costs']}
          onClick={checkMenuClick}>{gettext('Costs')}</PgMenuItem>
        <PgMenuItem hasCheck value="explain_generic_plan" checked={checkedMenuItems['explain_generic_plan']}
          onClick={checkMenuClick}>{gettext('Generic Plan')}</PgMenuItem>
        <PgMenuItem hasCheck value="explain_memory" checked={checkedMenuItems['explain_memory']}
          onClick={checkMenuClick}>{gettext('Memory')}</PgMenuItem>
        {supportsExplainIO && (
          <PgMenuItem hasCheck value="explain_io" checked={Boolean(checkedMenuItems.explain_io)}
            onClick={checkMenuClick}>{gettext('I/O')}</PgMenuItem>
        )}
        <PgSubMenu alignCheck key="SERIALIZE" label={gettext('Serialize')}>
          <PgMenuItem hasCheck value="explain_serialize_text" checked={checkedMenuItems['explain_serialize_text']}
            onClick={checkMenuClick}>{gettext('Text')}</PgMenuItem>
          <PgMenuItem hasCheck value="explain_serialize_binary" checked={checkedMenuItems['explain_serialize_binary']}
            onClick={checkMenuClick}>{gettext('Binary')}</PgMenuItem>
        </PgSubMenu>
        <PgMenuItem hasCheck value="explain_settings" checked={checkedMenuItems['explain_settings']}
          onClick={checkMenuClick}>{gettext('Settings')}</PgMenuItem>
        <PgMenuItem hasCheck value="explain_summary" checked={checkedMenuItems['explain_summary']}
          onClick={checkMenuClick}>{gettext('Summary')}</PgMenuItem>
        <PgMenuItem hasCheck value="explain_timing" checked={checkedMenuItems['explain_timing']}
          onClick={checkMenuClick}>{gettext('Timing')}</PgMenuItem>
        <PgMenuItem hasCheck value="explain_verbose" checked={checkedMenuItems['explain_verbose']}
          onClick={checkMenuClick}>{gettext('Verbose')}</PgMenuItem>
        <PgMenuItem hasCheck value="explain_wal" checked={checkedMenuItems['explain_wal']}
          onClick={checkMenuClick}>{gettext('Wal')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={macrosMenuRef}
        open={openMenuName=='menu-macros'}
        onClose={onMenuClose}
        label={gettext('Macros Menu')}
      >
        <PgMenuItem onClick={onManageMacros}>{gettext('Manage macros')}</PgMenuItem>
        <PgMenuItem onClick={onAddToMacros}>{gettext('Add to macros')}</PgMenuItem>
        <PgMenuDivider />
        {queryToolCtx.params?.macros?.map((m)=>{
          return (
            <PgMenuItem shortcut={{
              ...m,
              'key': {
                'key_code': m.key_code,
                'char': m.key,
              },
            }} onClick={()=>executeMacro(m)} key={m.name}>
              {m.name}
            </PgMenuItem>
          );
        })}
      </PgMenu>
    </>)
  );
}

MainToolBar.propTypes = {
  containerRef: CustomPropTypes.ref,
  onFilterClick: PropTypes.func,
  onManageMacros: PropTypes.func,
  onAddToMacros: PropTypes.func
};
