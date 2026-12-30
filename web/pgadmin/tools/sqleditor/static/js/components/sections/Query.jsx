/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import React, {useContext, useCallback, useEffect, useMemo, useState } from 'react';
import { pickedCompletion } from '@codemirror/autocomplete';
import { syntaxTree } from '@codemirror/language';
import { EditorSelection } from '@codemirror/state';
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

// Check whether the quote at pos opens a quoted identifier according to the
// SQL syntax tree, rather than just from adjacency: a quote right before the
// replacement range may be the closing quote of the previous identifier.
function isOpeningIdentifierQuote(state, pos, tree, selectionQuotePositions) {
  if (pos < 0 || state.sliceDoc(pos, pos + 1) !== '"') {
    return false;
  }
  if (tree.length <= pos) {
    // No SQL grammar is loaded (plain editor mode), or the syntax tree has
    // not reached this position yet (very large scripts). Fall back to the
    // character-level check that the user typed an opening quote.
    return true;
  }
  const node = tree.resolveInner(pos, 1);
  if (node.name !== 'QuotedIdentifier') {
    return false;
  }
  if (node.from === pos) {
    return true;
  }
  // With several unfinished quoted identifiers, the parser can pair a quote
  // opening an earlier selection with this one. Treat it as an opening quote
  // when it is paired with the quote opening another matching range.
  return node.to === pos + 1 && selectionQuotePositions.has(node.from);
}

function isClosingIdentifierQuote(state, pos, tree) {
  if (pos < 0 || pos >= state.doc.length ||
      state.sliceDoc(pos, pos + 1) !== '"') {
    return false;
  }
  if (tree.length <= pos) {
    return true;
  }
  const node = tree.resolveInner(pos, 1);
  return node.name === 'QuotedIdentifier' &&
    node.from < pos && node.to === pos + 1;
}

// Identifiers that need quoting (e.g. names containing upper-case letters)
// come back already wrapped in double quotes. Drop a quote that the user has
// already typed so that completing it does not double the quote. If a closing
// quote is already present after the range, replace it too so the cursor ends
// up after the completed identifier.
function getCompletionEdit(state, key, from, to, tree, selectionQuotePositions) {
  if (!key.startsWith('"')) {
    return {text: key, to};
  }
  let text = key;
  let end = to;
  if (isOpeningIdentifierQuote(
    state, from - 1, tree, selectionQuotePositions
  )) {
    text = text.slice(1);
    if (isClosingIdentifierQuote(state, to, tree)) {
      end = to + 1;
    }
  }
  return {text, to: end};
}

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
              label: key, type: res.data.data.result[key].object_type,
              // Compute the quote trimming separately for every selection
              // range, as CodeMirror applies one transaction to all ranges.
              apply: (view, completion, from, to)=>{
                const state = view.state;
                const { main } = state.selection;
                const fromOff = from - main.from;
                const toOff = to - main.from;
                const mainText = state.sliceDoc(from, to);
                const matches = (range)=> range == main || from == to ||
                  state.sliceDoc(range.from + fromOff,
                    range.from + toOff) == mainText;
                const selectionQuotePositions = new Set(
                  state.selection.ranges.filter(matches).map((range)=>
                    range.from + fromOff - 1
                  )
                );
                const tree = syntaxTree(state);
                view.dispatch({
                  ...state.changeByRange((range)=>{
                    if (!matches(range)) {
                      return { range };
                    }
                    const rangeFrom = range.from + fromOff;
                    const rangeTo = to == main.from ? range.to :
                      range.from + toOff;
                    const edit = getCompletionEdit(
                      state, key, rangeFrom, rangeTo, tree,
                      selectionQuotePositions
                    );
                    const lines = state.toText(edit.text);
                    return {
                      changes: {
                        from: rangeFrom, to: edit.to, insert: lines,
                      },
                      range: EditorSelection.cursor(rangeFrom + lines.length),
                    };
                  }),
                  scrollIntoView: true,
                  userEvent: 'input.complete',
                  annotations: pickedCompletion.of(completion),
                });
              },
            })),
            // Reuse these suggestions only while the user is still typing the
            // same identifier. A separator such as "." starts a new context
            // (public. needs the tables, not the names starting with p), so
            // CodeMirror then asks the server again.
            validFor: (text)=>{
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

  const highlightError = (cmObj, {errormsg: result, data}, executeCursor)=>{
    let errorLineNo = 0,
      startMarker = 0,
      endMarker = 0,
      selectedLineNo = 1,
      origQueryLen = cmObj.getValue().length;

    cmObj.removeErrorMark();

    // In case of selection we need to find the actual line no
    if (cmObj.getSelection().length > 0 || executeCursor) {
      selectedLineNo = cmObj.getCurrentLineNo();
      origQueryLen = cmObj.getLine(selectedLineNo).length;
    }

    // Fetch the LINE string using regex from the result
    let line = /LINE (\d+)/.exec(result),
      // Fetch the Character string using regex from the result
      char = /Character: (\d+)/.exec(result);

    // If line and character is null then no need to mark
    if (line != null && char != null) {
      errorLineNo = parseInt(line[1]) + selectedLineNo - 1;
      let errorCharNo = parseInt(char[1]) - 1;

      /* If explain query has been run we need to
        calculate the character number.
      */
      if(data.explain_query_length) {
        let explainQueryLen = data.explain_query_length - parseInt(char[1]);
        errorCharNo = origQueryLen - explainQueryLen - 1;
      }

      /* We need to loop through each line till the error line and
        * count the total no of character to figure out the actual
        * starting/ending marker point for the individual line. We
        * have also added 1 per line for the "\n" character.
        */
      let prevLineChars = 0;
      for (let i = selectedLineNo; i < errorLineNo; i++)
        prevLineChars += cmObj.getLine(i).length;

      /* Marker starting point for the individual line is
        * equal to error character index minus total no of
        * character till the error line starts.
        */
      startMarker = errorCharNo - prevLineChars;

      // Find the next space from the character or end of line
      let errorLine = cmObj.getLine(errorLineNo);

      if (_.isUndefined(errorLine)) return;
      endMarker = errorLine.indexOf(' ', startMarker);
      if (endMarker < 0)
        endMarker = errorLine.length;

      // Mark the error text
      cmObj.setErrorMark({
        line: errorLineNo,
        pos: startMarker,
      }, {
        line: errorLineNo,
        pos: endMarker,
      });

      cmObj.focus();
      cmObj.setCursor(errorLineNo, endMarker);
    }
  };
  const triggerExecution = (explainObject, macroSQL, executeCursor=false)=>{
    if(queryToolCtx.params.is_query_tool) {
      let external = null;
      let query = editor.current?.getSelection();
      /* getSelection() flattens all selection ranges joined by the line
       * separator (to support running non-continuous highlighted blocks).
       * When nothing is actually highlighted this can still yield a
       * whitespace-only string (e.g. several empty cursors joined by
       * newlines), which is truthy and would suppress the cursor /
       * whole-editor fallbacks below - making ALT+F5 (Execute query) do
       * nothing. Treat a whitespace-only selection as no selection. #10109 */
      if(!query?.trim()) {
        query = '';
      }
      if(!_.isEmpty(macroSQL)) {
        const regex = /\$SELECTION\$/gi;
        query =  macroSQL.replace(regex, query);
        external = true;
      } else if(executeCursor || explainObject) {
        /* Execute query at cursor position or explain query at cursor position */
        query = query || editor.current?.getQueryAt(editor.current?.state.selection.main.head).value || '';
      } else {
        /* Normal execution */
        query = query || editor.current?.getValue() || '';
      }
      if(query) {
        eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, query, {explainObject, macroSQL, external, executeCursor});
      }
    } else {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.EXECUTION_START, null, {});
    }
  };

  useEffect(()=>{
    // An editor that is enabled late must not take the focus from another panel,
    // from a field or another tool in the main window, or from another tab. A tab
    // behind one is an iframe without a size, but can still have the focus.
    const mainFocus = window.parent.document.activeElement;
    if(queryToolCtx.editor_disabled || !window.innerWidth || document.activeElement != document.body
      || (mainFocus != window.frameElement && mainFocus.offsetWidth && mainFocus.matches('input, textarea, [contenteditable], iframe'))) return;
    (queryToolCtx.params.is_query_tool|| queryToolCtx.preferences.view_edit_promotion_warning) && editor.current.focus();
  }, [queryToolCtx.editor_disabled]);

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
