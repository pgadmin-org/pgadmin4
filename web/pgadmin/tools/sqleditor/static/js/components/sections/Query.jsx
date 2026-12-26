/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import React, {useContext, useCallback, useEffect, useMemo, useState } from 'react';
import { QueryToolContext, QueryToolEventsContext } from '../QueryToolComponent';
import CodeMirror from '../../../../../../static/js/components/ReactCodeMirror';
import { PANELS, QUERY_TOOL_EVENTS, MODAL_DIALOGS } from '../QueryToolConstants';
import url_for from 'sources/url_for';
import { LayoutDockerContext, LAYOUT_EVENTS } from '../../../../../../static/js/helpers/Layout';
import ConfirmSaveContent from '../../../../../../static/js/Dialogs/ConfirmSaveContent';
import gettext from 'sources/gettext';
import { isMac } from '../../../../../../static/js/keyboard_shortcuts';
import { checkTrojanSource, isShortcutValue, parseKeyEventValue, parseShortcutValue } from '../../../../../../static/js/utils';
import { usePgAdmin } from '../../../../../../static/js/PgAdminProvider';
import ConfirmPromotionContent from '../dialogs/ConfirmPromotionContent';
import ConfirmExecuteQueryContent from '../dialogs/ConfirmExecuteQueryContent';
import usePreferences from '../../../../../../preferences/static/js/store';
import { getTitle } from '../../sqleditor_title';
import PropTypes from 'prop-types';
import { useApplicationState } from '../../../../../../settings/static/ApplicationStateProvider';
import { useDelayDebounce } from '../../../../../../static/js/custom_hooks';
import { FileManagerUtils } from '../../../../../../misc/file_manager/static/js/components/FileManager';


// Wait this long after the last keystroke before asking the server for
// suggestions, so that fast typing does not flood it with catalog queries.
// The delay is applied by CodeMirror (activateOnTypingDelay), which restarts
// it on every keystroke but skips it for an explicit Ctrl+Space, including
// one pressed while a typing delay is still pending.
export const AUTOCOMPLETE_DEBOUNCE_MS = 300;

export async function registerAutocomplete(editor, api, transId) {
  editor.registerAutocomplete((context, onAvailable)=>{
    return new Promise((resolve, reject)=>{
      const url = url_for('sqleditor.autocomplete', {
        'trans_id': transId,
      });
      const word = context.matchBefore(/[\w$]*/);
      const fullSql = context.state.doc.toString();
      const sqlTillCur = context.state.sliceDoc(0, context.state.selection.main.head);
      const controller = new AbortController();

      // CodeMirror aborts the query when the completion is reset (Escape,
      // the cursor moves away, the list is closed). Cancel the request in the
      // browser. The server still runs it to the end. Typing does not abort
      // it: CodeMirror keeps the running query and reuses its result through
      // validFor, so a slow server is not sent a new request on every pause.
      context.addEventListener('abort', () => {
        controller.abort();
        resolve(null);
      });

      api.post(url, JSON.stringify([fullSql, sqlTillCur]), {signal: controller.signal})
        .then((res) => {
          onAvailable();
          resolve({
            from: word.from,
            options: Object.keys(res.data.data.result).map((key)=>({
              label: key, type: res.data.data.result[key].object_type
            })),
            // Reuse these suggestions only while the user is still typing the
            // same identifier. A separator such as "." starts a new context
            // (public. needs the tables, not the names starting with p), so
            // CodeMirror then asks the server again.
            validFor: (text, from)=>{
              return /^[\w$]*$/.test(text) && text.startsWith(word.text);
            }
          });
        })
        .catch((err) => {
          onAvailable();
          if(controller.signal.aborted) {
            resolve(null);
            return;
          }
          reject(err instanceof Error ? err : Error(gettext('Something went wrong')));
        });
    });
  }, {activateOnTypingDelay: AUTOCOMPLETE_DEBOUNCE_MS});
}

// PostgreSQL positions are one-based within the submitted SQL. CodeMirror
// uses one-based lines but zero-based offsets in the entire document.
export function highlightError(cmObj, error, executeCursor) {
  cmObj.removeErrorMark();
  const result = error?.errormsg ?? error;
  const data = error?.data ?? {};
  const line = /LINE (\d+)/.exec(result);
  const char = /Character: (\d+)/.exec(result);
  if (!line || !char || !Number(line[1]) || !Number(char[1])) return;

  const {doc, selection} = cmObj.state;
  const selected = cmObj.getSelection();
  let offset = 0;
  let origQueryLen = doc.length;
  if (selected.trim()) {
    const sel = selection.main;
    offset = Math.min(sel.from, sel.to);
    origQueryLen = Math.min(selected.length, sel.to - sel.from);
  } else if (executeCursor) {
    const query = cmObj.getQueryAt(selection.main.head);
    if (!query?.value) return;
    // getQueryAt trims whitespace from the text, but not its boundaries.
    const raw = doc.sliceString(query.from, query.to);
    offset = query.from + raw.length - raw.trimStart().length;
    origQueryLen = query.value.length;
  }

  const firstLine = doc.lineAt(offset);
  const statementLine = firstLine.number + (data.statement_start_line ?? 1) - 1;
  const errorLineNo = statementLine + Number(line[1]) - 1;
  if (!Number.isInteger(statementLine) || statementLine < firstLine.number ||
      errorLineNo > doc.lines) return;
  const lineStart = statementLine === firstLine.number ? offset : doc.line(statementLine).from;
  const source = doc.sliceString(offset, offset + origQueryLen);
  // PostgreSQL and the Python splitter count Unicode code points. CodeMirror
  // positions count UTF-16 units. Convert only on the error path.
  const characters = Array.from(source);
  const statementStart = data.statement_start ??
    (Array.from(doc.sliceString(offset, lineStart)).length + (data.statement_start_col ?? 0));
  const prefix = data.explain_prefix_length ?? Math.max(0, (data.explain_query_length || 0) - characters.length);
  const position = statementStart + Number(char[1]) - 1 - prefix;
  if (!Number.isInteger(position) || position < 0 || position >= characters.length) return;
  const errorLine = cmObj.getLine(errorLineNo);
  // Line starts include one character per newline, including blank lines.
  const prevLineChars = doc.line(errorLineNo).from - offset;
  const column = characters.slice(0, position).join('').length - prevLineChars;
  const startMarker = Math.max(0, Math.min(column, errorLine.length));
  const remaining = offset + origQueryLen - doc.line(errorLineNo).from;
  const space = errorLine.indexOf(' ', startMarker);
  const endMarker = Math.min(remaining, space < 0 ? errorLine.length : space);
  if (!Number.isInteger(startMarker) || endMarker <= startMarker) return;
  cmObj.setErrorMark({line: errorLineNo, pos: startMarker}, {line: errorLineNo, pos: endMarker});
  cmObj.focus();
  cmObj.setCursor(errorLineNo, endMarker);
}

export function getExecutionSql(editor, {explainObject, executeCursor, multiResults, macroSQL}) {
  const selection = editor.getSelection();
  // Multiple empty cursors can produce whitespace alone.
  const selected = selection?.trim() ? selection : '';
  if (macroSQL) return macroSQL.replace(/\$SELECTION\$/gi, selected);
  if (selected) return selected;
  if (explainObject ? !multiResults : executeCursor) {
    return editor.getQueryAt(editor.state.selection.main.head)?.value || '';
  }
  return editor.getValue() || '';
}

export default function Query({onTextSelect, setQtStatePartial}) {
  const editor = React.useRef();
  const eventBus = useContext(QueryToolEventsContext);
  const queryToolCtx = useContext(QueryToolContext);
  const layoutDocker = useContext(LayoutDockerContext);
  const lastCursorPos = React.useRef();
  const pgAdmin = usePgAdmin();
  const { saveToolData, isSaveToolDataEnabled } = useApplicationState();
  const preferencesStore = usePreferences();
  const modalId = MODAL_DIALOGS.QT_CONFIRMATIONS;
  const fmUtilsObj = useMemo(()=>new FileManagerUtils(queryToolCtx.api, {}), []);
  const initialTransIdRef = React.useRef(queryToolCtx.params.trans_id);
  const currentFile = React.useRef(queryToolCtx.current_file);
  const saveQueue = React.useRef(Promise.resolve());
  const saveEditorState = React.useRef();

  saveEditorState.current = (fileName, isDirty, content) => saveToolData(
    'sqleditor',
    {
      connection_list: queryToolCtx.connection_list,
      open_file_name: fileName,
      is_editor_dirty: isDirty,
      toolbar_options: queryToolCtx.toolbarOptionsRef?.current,
    },
    initialTransIdRef.current || queryToolCtx.params.trans_id,
    content,
  );

  // A pending autosave must finish before a newer file save and its snapshot.
  const queueSave = (save) => {
    const pendingSave = saveQueue.current.then(save);
    saveQueue.current = pendingSave.catch(()=>{});
    return pendingSave;
  };

  const multiResults = React.useRef(false);
  multiResults.current = Boolean(queryToolCtx.preferences.sqleditor.multi_result_sets);

  const triggerExecution = (explainObject, macroSQL, executeCursor=false)=>{
    if(queryToolCtx.params.is_query_tool) {
      const query = getExecutionSql(editor.current, {
        explainObject, executeCursor, macroSQL, multiResults: multiResults.current,
      });
      if(query) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, query, {
          explainObject, macroSQL, external: Boolean(macroSQL),
          executeCursor: explainObject ? !multiResults.current : executeCursor,
        });
      }
    } else {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, null, {});
    }
  };

  useEffect(()=>{
    layoutDocker.eventBus.registerListener(LAYOUT_EVENTS.ACTIVE, (currentTabId)=>{
      currentTabId == PANELS.QUERY && editor.current.focus();
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION, triggerExecution);

    eventBus.registerListener(QUERY_TOOL_EVENTS.EXECUTE_CURSOR_WARNING, checkUnderlineQueryCursorWarning);

    eventBus.registerListener(QUERY_TOOL_EVENTS.HIGHLIGHT_ERROR, (result, executeCursor)=>{
      if(result) {
        highlightError(editor.current, result, executeCursor);
      } else {
        editor.current.removeErrorMark();
      }
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.LOAD_FILE, async (fileName, storage)=>{
      const result = await fmUtilsObj.loadFile(fileName, storage);
      if (result.success) {
        const queryContent = result.data;
        editor.current.setValue(queryContent);
        //Check the file content for Trojan Source
        checkTrojanSource(queryContent);
        eventBus.fireEvent(QUERY_TOOL_EVENTS.LOAD_FILE_DONE, fileName, true, storage);
        // Detect line separator from content and editor's EOL.
        const lineSep = editor.current?.detectEOL(queryContent);
        // Update the EOL if it differs from the current editor EOL
        setQtStatePartial({ eol: lineSep });
        // Mark the editor content as clean
        editor.current?.markClean();

      } else {
        console.error('Failed to load file:', result.error);
        eventBus.fireEvent(QUERY_TOOL_EVENTS.LOAD_FILE_DONE, null, false, storage);
        pgAdmin.Browser.notifier.errorText(result.error);
      }
    } );

    eventBus.registerListener(QUERY_TOOL_EVENTS.LOAD_FILE_DONE, (fileName, success = true)=>{
      if (success) currentFile.current = fileName;
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.SAVE_FILE, async (fileName)=>{
      const view = editor.current;
      const savedDoc = view.state.doc;
      const lineSeparator = view.getEOL();
      const fileContent = view.getValue(false, true);
      try {
        await queueSave(async ()=>{
          await queryToolCtx.api.post(url_for('file_manager.save_file'), {
            'file_name': decodeURI(fileName),
            'file_content': fileContent,
          });
          currentFile.current = fileName;
          const saveState = isSaveToolDataEnabled('sqleditor');
          if (saveState) {
            await saveEditorState.current(fileName, false, fileContent);
          }
          view.markClean(savedDoc, lineSeparator);
          // Changing the clean baseline does not emit an editor change.
          if (saveState && view.isDirty()) {
            eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA);
          }
        });
        eventBus.fireEvent(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, fileName, true, view.isDirty());
        pgAdmin.Browser.notifier.success(gettext('File saved successfully.'));
      } catch (err) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, null, false);
        eventBus.fireEvent(QUERY_TOOL_EVENTS.HANDLE_API_ERROR, err);
      }
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.COPY_TO_EDITOR, (text)=>{
      editor.current?.setValue(text);
      eventBus.fireEvent(QUERY_TOOL_EVENTS.FOCUS_PANEL, PANELS.QUERY);
      setTimeout(()=>{
        editor.current?.focus();
        editor.current?.setCursor(editor.current.lineCount(), 0);
      }, 250);
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.NLQ_INSERT_SQL, (sql)=>{
      const view = editor.current;
      if (!view || typeof sql !== 'string' || !sql.trim()) return;
      view.replaceSelection(sql);
      view.dispatch({
        selection: {anchor: view.state.selection.main.to},
        scrollIntoView: true,
      });
      view.focus();
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, (value, focus=true)=>{
      focus && editor.current?.focus();
      editor.current?.setValue(value, !queryToolCtx.params.is_query_tool);
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_QUERY_CHANGE, ()=>{
      change();
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.CHANGE_EOL, (lineSep)=>{
      // Set the new EOL character in the editor.
      editor.current?.setEOL(lineSep);
      eventBus.fireEvent(QUERY_TOOL_EVENTS.QUERY_CHANGED, editor.current?.isDirty());
    });

    eventBus.registerListener(QUERY_TOOL_EVENTS.EDITOR_TOGGLE_CASE, ()=>{
      let selectedText = editor.current?.getSelection();
      if (!selectedText) return;

      if (selectedText === selectedText.toUpperCase()) {
        editor.current.replaceSelection(selectedText.toLowerCase());
      } else {
        editor.current.replaceSelection(selectedText.toUpperCase());
      }
    });

    const lastFocus = ()=>{
      editor.current.focus();
      if(lastCursorPos.current) {
        editor.current.setCursor(lastCursorPos.current.line, lastCursorPos.current.ch);
      }
    };

    eventBus.registerListener(QUERY_TOOL_EVENTS.EDITOR_LAST_FOCUS, lastFocus);
    setTimeout(()=>{
      (queryToolCtx.params.is_query_tool|| queryToolCtx.preferences.view_edit_promotion_warning) && editor.current.focus();
    }, 250);

    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA, ()=>{
      setSaveQtData(true);
    });

  }, []);

  useEffect(()=>{
    const warnSaveTextClose = ()=>{
      if(!editor.current.isDirty() || !queryToolCtx.preferences?.sqleditor.prompt_save_query_changes) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_TXN_CLOSE);
        return;
      }
      queryToolCtx.modal.showModal(gettext('Save query changes?'), (closeModal)=>(
        <ConfirmSaveContent
          closeModal={closeModal}
          text={gettext('The query text has changed. Do you want to save changes?')}
          onDontSave={()=>{
            eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_TXN_CLOSE);
          }}
          onSave={()=>{
            // The file dialog reports cancel twice (button, then dialog close).
            let closeAttemptDone = false;
            const unregisterDone = eventBus.registerListener(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, (_f, success)=>{
              closeAttemptDone = true;
              if(success) {
                eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_TXN_CLOSE);
              } else {
                queryToolCtx.keepTabInCloseBatch();
              }
            }, true);
            // Cancelling Save As must end this close attempt. Leaving the
            // listener in place would close the tab on a later save.
            eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_FILE, false, ()=>{
              if(closeAttemptDone) {
                return;
              }
              closeAttemptDone = true;
              unregisterDone();
              queryToolCtx.keepTabInCloseBatch();
            });
          }}
        />
      ), {id: modalId, onClose: ()=>queryToolCtx.keepTabInCloseBatch()});
    };

    const createKeyObjectFromShortcut = (pref)=>{
      // this function creates a key object from the shortcut preference
      let key = {
        keyCode: pref.key.key_code,
        metaKey: false,
        ctrlKey: pref.control,
        shiftKey: pref.shift,
        altKey: pref.alt,
      };
      if(isMac() && pref.ctrl_is_meta) {
        key.metaKey = pref.control;
        key.ctrlKey = false;
      }
      return key;
    };

    const unregisterEditorExecCmd = eventBus.registerListener(QUERY_TOOL_EVENTS.EDITOR_EXEC_CMD, (cmd='')=>{
      let key = {}, gotolinecol = queryToolCtx.preferences.editor.goto_line_col,
        formatSql = queryToolCtx.preferences.editor.format_sql;
      switch(cmd) {
      case 'gotoLineCol':
        key = createKeyObjectFromShortcut(gotolinecol);
        break;
      case 'formatSql':
        key = createKeyObjectFromShortcut(formatSql);
        break;
      default:
        editor.current?.execCommand(cmd);
        return;
      }
      editor.current?.fireDOMEvent(new KeyboardEvent('keydown', key));
    });

    const unregisterFindReplace = eventBus.registerListener(QUERY_TOOL_EVENTS.EDITOR_FIND_REPLACE, (replace=false)=>{
      let findShortcut = queryToolCtx.preferences.editor.find;
      let replaceShortcut = queryToolCtx.preferences.editor.replace;
      let key ={};
      editor.current?.focus();
      if (!replace) {
        key = createKeyObjectFromShortcut(findShortcut);
      } else {
        key = createKeyObjectFromShortcut(replaceShortcut);
      }
      editor.current?.fireDOMEvent(new KeyboardEvent('keydown', key));
    });

    const unregisterWarn = eventBus.registerListener(QUERY_TOOL_EVENTS.WARN_SAVE_TEXT_CLOSE, warnSaveTextClose);

    return ()=>{
      unregisterWarn();
      unregisterEditorExecCmd();
      unregisterFindReplace();
    };
  }, [queryToolCtx.preferences]);

  useEffect(()=>{
    registerAutocomplete(editor.current, queryToolCtx.api, queryToolCtx.params.trans_id);
  }, [queryToolCtx.params.trans_id]);

  const cursorActivity = useCallback(_.debounce((cursor)=>{
    if (queryToolCtx.preferences.sqleditor.underline_query_cursor){
      let {from, to}=editor.current.getQueryAt(editor.current?.state.selection.head);
      editor.current.setQueryHighlightMark(from,to);
    }

    lastCursorPos.current = cursor;
    eventBus.fireEvent(QUERY_TOOL_EVENTS.CURSOR_ACTIVITY, [lastCursorPos.current.line, lastCursorPos.current.ch+1]);
  }, 100), []);

  const change = useCallback(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.QUERY_CHANGED, editor.current.isDirty());
    const value = editor.current.getValue() || '';
    const isDirty = editor.current.isDirty();
    if(isSaveToolDataEnabled('sqleditor') && (isDirty || value.length === 0)){
      eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA);
    }

    if(!queryToolCtx.params.is_query_tool && editor.current.isDirty()){
      if(queryToolCtx.preferences.sqleditor.view_edit_promotion_warning){
        checkViewEditDataPromotion();
      } else {
        promoteToQueryTool();
      }
    }
  }, []);


  const [saveQtData, setSaveQtData] = useState(false);
  
  useDelayDebounce(() => {
    queueSave(()=>{
      setSaveQtData(false);
      const view = editor.current;
      if (view) {
        return saveEditorState.current(currentFile.current, view.isDirty(), view.getValue());
      }
    });
  }, saveQtData, 500);

  const closePromotionWarning = (closeModal)=>{
    if(editor.current.isDirty()) {
      editor.current.execCommand('undo');
      closeModal?.();
    }
  };

  const checkViewEditDataPromotion = () => {
    queryToolCtx.modal.showModal(gettext('Promote to Query Tool'), (closeModal) =>{
      return (<ConfirmPromotionContent
        closeModal={closeModal}
        text={'Manually editing the query will cause this View/Edit Data tab to be converted to a Query Tool tab. You will be able to edit the query text freely, but no longer be able to use the toolbar buttons for sorting and filtering data. </br> Do you wish to continue?'}
        onContinue={(formData)=>{
          promoteToQueryTool();
          let cursor = editor.current.getCursor();
          editor.current.setValue(editor.current.getValue());
          editor.current.setCursor(cursor.line, cursor.ch);
          editor.current.focus();
          let title = getTitle(pgAdmin, queryToolCtx.preferences.browser, null,null,queryToolCtx.params.server_name, queryToolCtx.params.dbname, queryToolCtx.params.user);
          queryToolCtx.updateTitle(title);
          preferencesStore.setPreference(formData);
          return true;
        }}
        onClose={()=>{
          closePromotionWarning(closeModal);
        }}
      />);
    }, {
      onClose:()=>{
        closePromotionWarning();
      }
    });
  };

  const checkUnderlineQueryCursorWarning = () => {
    let query = editor.current?.getSelection();
    /* Ignore a whitespace-only selection so the warning previews the query
     * under the cursor, matching triggerExecution. #10109 */
    if(!query?.trim()) {
      query = '';
    }
    query = query || editor.current?.getQueryAt(editor.current?.state.selection.main.head).value || '';
    query && queryToolCtx.modal.showModal(gettext('Execute query'), (closeModal) =>{
      return (<ConfirmExecuteQueryContent
        closeModal={closeModal}
        text={query}
        onContinue={(formData)=>{
          preferencesStore.setPreference(formData);
          eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_EXECUTION, null, '', true);
        }}
        onClose={()=>{
          closeModal?.();
        }}
      />);
    }, {
      onClose:(closeModal)=>{
        closeModal?.();
      }
    });
  };

  const promoteToQueryTool = () => {
    if(!queryToolCtx.params.is_query_tool){
      queryToolCtx.toggleQueryTool();
      queryToolCtx.params.is_query_tool = true;
      eventBus.fireEvent(QUERY_TOOL_EVENTS.PROMOTE_TO_QUERY_TOOL);
    }
  };

  const shortcutOverrideKeys = useMemo(
    ()=>{
      // omit CM internal shortcuts
      const queryToolPref = _.omit(queryToolCtx.preferences.sqleditor, ['indent', 'unindent']);
      const queryToolShortcuts = Object.values(queryToolPref)
        .filter((p)=>isShortcutValue(p))
        .map((p)=>parseShortcutValue(p));

      return [{
        any: (_v, e)=>{
          const eventStr = parseKeyEventValue(e);
          if(queryToolShortcuts.includes(eventStr)) {
            queryToolCtx.mainContainerRef?.current?.dispatchEvent(new KeyboardEvent('keydown', {
              which: e.which,
              keyCode: e.keyCode,
              altKey: e.altKey,
              shiftKey: e.shiftKey,
              ctrlKey: e.ctrlKey,
              metaKey: e.metaKey,
            }));
            e.preventDefault();
            e.stopPropagation();
            return true;
          }
          return false;
        },
      }];
    },
    [queryToolCtx.preferences]
  );

  return <CodeMirror
    currEditor={(obj)=>{
      editor.current=obj;
    }}
    value={''}
    onCursorActivity={cursorActivity}
    onChange={change}
    autocomplete={true}
    customKeyMap={shortcutOverrideKeys}
    onTextSelect={onTextSelect}
    disabled={queryToolCtx.editor_disabled}
    sqlFileDrop={true}
  />;
}


Query.propTypes = {
  onTextSelect: PropTypes.func,
  setQtStatePartial: PropTypes.func
};
