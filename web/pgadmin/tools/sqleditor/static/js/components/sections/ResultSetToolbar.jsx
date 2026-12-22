/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import React, {useContext, useCallback, useEffect, useRef, useState} from 'react';
import { styled } from '@mui/material/styles';
import { Box, ClickAwayListener, Portal, Unstable_TrapFocus as FocusTrap } from '@mui/material';
import { DefaultButton, PgButtonGroup, PgIconButton } from '../../../../../../static/js/components/Buttons';
import KeyboardArrowDownIcon from '@mui/icons-material/KeyboardArrowDown';
import PlaylistAddRoundedIcon from '@mui/icons-material/PlaylistAddRounded';
import FileCopyRoundedIcon from '@mui/icons-material/FileCopyRounded';
import DeleteRoundedIcon from '@mui/icons-material/DeleteRounded';
import TimelineRoundedIcon from '@mui/icons-material/TimelineRounded';
import { PasteIcon, RecordViewIcon, SQLQueryIcon, SaveDataIcon } from '../../../../../../static/js/components/ExternalIcon';
import GetAppRoundedIcon from '@mui/icons-material/GetAppRounded';
import FastForwardRoundedIcon from '@mui/icons-material/FastForwardRounded';
import FastRewindRoundedIcon from '@mui/icons-material/FastRewindRounded';
import SkipNextRoundedIcon from '@mui/icons-material/SkipNextRounded';
import SkipPreviousRoundedIcon from '@mui/icons-material/SkipPreviousRounded';
import EditRoundedIcon from '@mui/icons-material/EditRounded';
import EditOffRoundedIcon from '@mui/icons-material/EditOffRounded';
import CheckRoundedIcon from '@mui/icons-material/CheckRounded';
import AllInboxRoundedIcon from '@mui/icons-material/AllInboxRounded';

import {QUERY_TOOL_EVENTS, RESULT_DOWNLOAD_FORMATS, DEFAULT_RESULT_DOWNLOAD_FORMAT} from '../QueryToolConstants';
import { QueryToolContext, QueryToolEventsContext } from '../QueryToolComponent';
import { PgMenu, PgMenuItem } from '../../../../../../static/js/components/Menu';
import gettext from 'sources/gettext';
import { useDelayedCaller, useKeyboardShortcuts } from '../../../../../../static/js/custom_hooks';
import { copyToClipboard } from '../../../../../../static/js/clipboard';
import CopyData from '../QueryToolDataGrid/CopyData';
import PropTypes from 'prop-types';
import CodeMirror from '../../../../../../static/js/components/ReactCodeMirror';
import { setEditorPosition } from '../QueryToolDataGrid/Editors';
import { InputText } from '../../../../../../static/js/components/FormComponents';
import { isEmptyString, minMaxValidator } from '../../../../../../static/js/validators';

const StyledDiv = styled('div')(({theme})=>({
  padding: '2px',
  display: 'flex',
  alignItems: 'center',
  flexWrap: 'wrap',
  rowGap: '4px',
  backgroundColor: theme.otherVars.editorToolbarBg,
  justifyContent: 'space-between',
  ...theme.mixins.panelBorder.bottom,

  '& .PaginationInputs': {
    display: 'flex',
    alignItems: 'center',
    gap: '4px',

    '& .PaginationInputs-divider': {
      ...theme.mixins.panelBorder.right,
    }
  }
}));

const StyledEditor = styled('div')(({theme})=>({
  position: 'absolute',
  backgroundColor: theme.palette.background.default,
  fontSize: '12px',
  ...theme.mixins.panelBorder.all,
  maxWidth:'50%',
  /* Leave room for the editor's find and go to line dialogs, which are 250px
     wide and sit over the top right of the query, and for the start of a short
     query beside them. This wins over the cap in a narrow window. */
  minWidth: 'min(400px, calc(100% - 20px))',
  overflow:'hidden',
  outline: 0,
  /* The editor scrolls the query instead of the popup, so the dialogs, which
     are positioned against the editor, stay in view when a search moves to a
     match further down. The popup is positioned against the window, so this is
     the same 35% cap it had before, less its borders. */
  '& .cm-editor': {
    minHeight: '72px',
    maxHeight: 'calc(35vh - 2px)',
  },
  '& .cm-scroller': {
    overflow: 'auto',
  },
  '& .textarea': {
    border: 0,
    outline: 0,
    resize: 'both',
  },
  '& .DataOutputQuery-copyButton': {
    position: 'absolute',
    zIndex: 99,
    right: '4px',
    top: '4px',
  }
}));

const TABBABLE_SELECTOR = 'input, select, textarea, a[href], button, [tabindex], [contenteditable]:not([contenteditable="false"])';

/* MUI's default for the focus trap does not skip hidden elements, and the
   editor keeps its closed find and go to line dialogs in the DOM with
   visibility hidden, so the trap would try to wrap the focus onto them. */
function getVisibleTabbable(root) {
  const tabIndexOf = (node)=>(
    (!node.hasAttribute('tabindex') && node.contentEditable === 'true') ? 0 : node.tabIndex
  );
  return Array.from(root.querySelectorAll(TABBABLE_SELECTOR))
    .filter((node)=>tabIndexOf(node) >= 0 && !node.disabled
      && window.getComputedStyle(node).visibility != 'hidden')
    .map((node, i)=>({node, i, tabIndex: tabIndexOf(node)}))
    .sort((a, b)=>{
      // Positive tab indexes come first, in order, then the rest in DOM order.
      if(a.tabIndex == b.tabIndex) return a.i - b.i;
      if(a.tabIndex == 0) return 1;
      if(b.tabIndex == 0) return -1;
      return a.tabIndex - b.tabIndex;
    })
    .map((a)=>a.node);
}

/* setEditorPosition() places the popup once, measuring against the toolbar,
   which is wider than the window when the window is narrow, so pull the popup
   back inside the window, keeping the right of the editor's dialogs visible. */
function keepInWindow(ele) {
  const overflow = ele.getBoundingClientRect().right + 10 - document.documentElement.clientWidth;
  if(overflow > 0) {
    ele.style.left = `${Math.max(ele.offsetLeft - overflow, 0)}px`;
  }
}

function ShowDataOutputQueryPopup({query, anchorRef, onClose}) {
  function onKeyDown(e) {
    if(e.keyCode == 13) {
      e.stopPropagation();
    } else if(e.key == 'Escape') {
      e.stopPropagation();
      /* The editor's find and go to line dialogs close themselves on Escape
         and mark it handled without stopping it, so leave the popup open. */
      if(e.defaultPrevented) {
        return;
      }
      onClose();
      anchorRef.current?.focus();
    }
  }

  const popupRef = useRef(null);
  const [isCopied, setIsCopied] = useState(false);
  // The editor's find and go to line dialogs would cover the copy button.
  const [editorDialogOpen, setEditorDialogOpen] = useState(false);
  const revertCopied = useDelayedCaller(()=>{
    setIsCopied(false);
  });

  /* The portal renders the popup after its first effects have run, so watch
     its size and the window's from here. The popup grows once the editor has
     rendered the query, and the window can narrow whilst the popup is open. */
  const stopWatchingRef = useRef(null);
  const setPopupRef = useCallback((ele)=>{
    popupRef.current = ele;
    stopWatchingRef.current?.();
    stopWatchingRef.current = null;
    if(ele) {
      setEditorPosition(anchorRef.current, ele, '.MuiBox-root', 29);
      const onResize = ()=>keepInWindow(ele);
      const observer = new ResizeObserver(onResize);
      observer.observe(ele);
      window.addEventListener('resize', onResize);
      stopWatchingRef.current = ()=>{
        observer.disconnect();
        window.removeEventListener('resize', onResize);
      };
    }
  }, []);

  /* The focus trap moves the focus into the popup when it opens and keeps
     Tab and Shift+Tab inside it. It does not enforce the focus, so a mouse
     click elsewhere still focuses whatever was clicked, and the click-away
     listener then closes the popup. A click on something that cannot take
     the focus leaves it on the body, so the focus goes back to the SQL
     button instead. */
  return (
    <Portal container={document.body}>
      <ClickAwayListener onClickAway={(e)=>{
        // The SQL button toggles the popup itself.
        if(!anchorRef.current?.contains(e.target)) {
          const active = document.activeElement;
          onClose();
          if(!active || active == document.body || popupRef.current?.contains(active)) {
            anchorRef.current?.focus();
          }
        }
      }}>
        <div>
          <FocusTrap open disableEnforceFocus disableRestoreFocus getTabbable={getVisibleTabbable}>
            <StyledEditor ref={setPopupRef} onKeyDown={onKeyDown} tabIndex={-1} role="dialog"
              aria-label={gettext('SQL query of data')}>
              {!editorDialogOpen && <PgIconButton size="small" className='DataOutputQuery-copyButton'
                icon={isCopied ? <CheckRoundedIcon /> : <FileCopyRoundedIcon />}
                title={isCopied ? gettext('Copied!') : gettext('Copy SQL')}
                onClick={async ()=>{
                  if(await copyToClipboard(query || '')) {
                    setIsCopied(true);
                    revertCopied(1500);
                  }
                }}
              />}
              <CodeMirror
                value={query || ''}
                className={'textarea'}
                readonly={true}
                onDialogToggle={setEditorDialogOpen}
              />
            </StyledEditor>
          </FocusTrap>
        </div>
      </ClickAwayListener>
    </Portal>
  );
}
ShowDataOutputQueryPopup.propTypes = {
  query: PropTypes.string,
  anchorRef: PropTypes.object,
  onClose: PropTypes.func,
};


function PaginationInputs({pagination, totalRowCount, clearSelection, serverCursor=false}) {
  const eventBus = useContext(QueryToolEventsContext);
  const [editPageRange, setEditPageRange] = useState(false);
  const [errorInputs, setErrorInputs] = useState({
    'from': false,
    'to': false,
    'pageNo': false
  });
  const [inputs, setInputs] = useState({
    from: pagination.rows_from ?? 0,
    to: pagination.rows_to ?? 0,
    pageNo: pagination.page_no ?? 0,
    pageCount: pagination.page_count ?? 0,
  });

  const fetchWindow = (from, to) => {
    eventBus.fireEvent(QUERY_TOOL_EVENTS.FETCH_WINDOW, from, to);
    clearSelection();
  };

  const goToPage = (pageNo)=>{
    const from = (pageNo-1) * pagination.page_size + 1;
    const to = from + pagination.page_size - 1;
    fetchWindow(from, to);
  };

  const onInputChange = (key, value)=>{
    setInputs((prev)=>({...prev, [key]: value}));
  };

  const onInputKeydown = (e)=>{
    if(e.code === 'Enter' && !errorInputs.from && !errorInputs.to) {
      e.preventDefault();
      fetchWindow(inputs.from, inputs.to);
    }
  };

  const onInputKeydownPageNo = (e)=>{
    if(e.code === 'Enter' && !errorInputs.pageNo) {
      e.preventDefault();
      goToPage(inputs.pageNo);
    }
  };

  useEffect(()=>{
    setInputs({
      from: pagination.rows_from ?? 0,
      to: pagination.rows_to ?? 0,
      pageNo: pagination.page_no ?? 0,
      pageCount: pagination.page_count ?? 0,
    });
  }, [pagination, editPageRange]);

  useEffect(()=>{
    // validate
    setErrorInputs((prev)=>{
      let errors = {...prev};

      if(minMaxValidator('', parseInt(inputs.pageNo), 1, parseInt(inputs.pageCount)) || isEmptyString(inputs.pageNo)) {
        errors.pageNo = true;
      } else {
        errors.pageNo = false;
      }
      if(minMaxValidator('', parseInt(inputs.from), 1, parseInt(inputs.to)) || isEmptyString(inputs.from)) {
        errors.from = true;
      } else {
        errors.from = false;
      }
      if(minMaxValidator('', parseInt(inputs.to), 1, totalRowCount) || isEmptyString(inputs.to)) {
        errors.to = true;
      } else {
        errors.to = false;
      }

      return errors;
    });
  }, [inputs]);

  return (
    <Box className='PaginationInputs'>
      {editPageRange ?
        <Box
          sx={{
            display: 'flex',
            gap: '2px',
            alignItems: 'center'
          }}>
          <div>{gettext('Showing rows:')}</div>
          <InputText
            type="int"
            size="small"
            controlProps={{maxLength: 7}}
            style={{
              maxWidth: '10ch'
            }}
            value={inputs.from}
            onChange={(value)=>onInputChange('from', value)}
            onKeyDown={onInputKeydown}
            error={errorInputs['from']}
          />
          <div>{gettext('to')}</div>
          <InputText
            type="int"
            size="small"
            controlProps={{maxLength: 7}}
            style={{
              maxWidth: '10ch'
            }}
            value={inputs.to}
            onChange={(value)=>onInputChange('to', value)}
            onKeyDown={onInputKeydown}
            error={errorInputs['to']}
          />
        </Box> : <span>{gettext('Showing rows: %s to %s', inputs.from, inputs.to)}</span>}
      {!serverCursor && <>
        <PgButtonGroup>
          {editPageRange && <PgIconButton size="xs"
            title={editPageRange ? gettext('Apply (or press Enter on input)') : gettext('Edit range')}
            onClick={()=>fetchWindow(inputs.from, inputs.to)}
            disabled={errorInputs.from || errorInputs.to} icon={<CheckRoundedIcon />}
          />}
          <PgIconButton size="xs"
            title={editPageRange ? gettext('Cancel edit') : gettext('Edit range')}
            onClick={()=>setEditPageRange((prev)=>!prev)}
            icon={editPageRange ? <EditOffRoundedIcon /> : <EditRoundedIcon />}
          />
        </PgButtonGroup>
        <div className='PaginationInputs-divider'></div>
        <PgButtonGroup>
          <PgIconButton size="xs"
            title={gettext('Show entire range')}
            disabled={inputs.from == 1 && inputs.to == totalRowCount}
            onClick={()=>{
              onInputChange('from', 1);
              onInputChange('to', totalRowCount);
              fetchWindow(1, totalRowCount);
            }}
            icon={<AllInboxRoundedIcon />}
          />
        </PgButtonGroup>
        <div className='PaginationInputs-divider'>&nbsp;</div>
        <span>{gettext('Page No:')}</span>
        <InputText
          type="int"
          size="small"
          controlProps={{maxLength: 7}}
          style={{
            maxWidth: '10ch'
          }}
          value={inputs.pageNo}
          onChange={(value)=>onInputChange('pageNo', value)}
          onKeyDown={onInputKeydownPageNo}
          error={errorInputs['pageNo']}
        />
        <span> {gettext('of')} {pagination.page_count}</span>
      </>}
      <div className='PaginationInputs-divider'>&nbsp;</div>
      <PgButtonGroup size="small">
        <PgIconButton title={gettext('First Page')} disabled={pagination.page_no <= 1} onClick={()=>goToPage(1)} icon={<SkipPreviousRoundedIcon />}/>
        <PgIconButton title={gettext('Previous Page')} disabled={pagination.page_no <= 1} onClick={()=>goToPage(pagination.page_no-1)} icon={<FastRewindRoundedIcon />}/>
        <PgIconButton title={gettext('Next Page')} disabled={(pagination.page_no == pagination.page_count && !serverCursor) || (serverCursor && pagination.next_page == 0)} onClick={()=>goToPage(pagination.page_no+1)} icon={<FastForwardRoundedIcon />}/>
        <PgIconButton title={gettext('Last Page')} disabled={pagination.page_no == pagination.page_count || serverCursor} onClick={()=>goToPage(pagination.page_count)} icon={<SkipNextRoundedIcon />} />
      </PgButtonGroup>
    </Box>
  );
}
PaginationInputs.propTypes = {
  pagination: PropTypes.object,
  totalRowCount: PropTypes.number,
  clearSelection: PropTypes.func,
  serverCursor: PropTypes.bool,
};
export function ResultSetToolbar({query, canEdit, canInsert, totalRowCount, pagination, allRowsSelect, recordView, onRecordViewToggle}) {
  const eventBus = useContext(QueryToolEventsContext);
  const queryToolCtx = useContext(QueryToolContext);
  const [dataOutputQueryBtn,setDataOutputQueryBtn] = useState(false);
  const dataOutputQueryBtnRef = useRef(null);
  const [buttonsDisabled, setButtonsDisabled] = useState({
    'save-data': true,
    'delete-rows': true,
    'copy-rows': true,
    'save-result': true,
  });
  const [menuOpenId, setMenuOpenId] = React.useState(null);
  const [checkedMenuItems, setCheckedMenuItems] = React.useState({});
  /* Menu button refs */
  const copyMenuRef = React.useRef(null);
  const pasetMenuRef = React.useRef(null);
  const downloadMenuRef = React.useRef(null);

  const queryToolPref = queryToolCtx.preferences.sqleditor;

  const setDisableButton = useCallback((name, disable=true)=>{
    setButtonsDisabled((prev)=>({...prev, [name]: disable}));
  }, []);
  const saveData = useCallback(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_DATA);
  }, []);
  const deleteRows = useCallback(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_DELETE_ROWS);
  }, []);
  const pasteRows = useCallback(async ()=>{
    let copyUtils = new CopyData({
      quoting: queryToolPref.results_grid_quoting,
      quote_char: queryToolPref.results_grid_quote_char,
      field_separator: queryToolPref.results_grid_field_separator,
    });
    let copiedRows = copyUtils.getCopiedRows();
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_ADD_ROWS, copiedRows, {fromClipboard: true, pasteSerials: checkedMenuItems['paste_with_serials']});
  }, [queryToolPref, checkedMenuItems['paste_with_serials']]);
  const copyData = ()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.COPY_DATA, checkedMenuItems['copy_with_headers']);
  };
  const copyDataAsMarkdown = ()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.COPY_DATA, true, 'markdown');
  };
  const addRow = useCallback(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_ADD_ROWS, [[]], {isNewRow: true});
  }, []);
  const downloadResult = useCallback((fmt=DEFAULT_RESULT_DOWNLOAD_FORMAT)=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_RESULTS, fmt);
  }, []);
  const showGraphVisualiser = useCallback(()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_GRAPH_VISUALISER);
  }, []);

  const openMenu = useCallback((e)=>{
    setMenuOpenId(e.currentTarget.name);
  }, []);
  const handleMenuClose = useCallback(()=>{
    setMenuOpenId(null);
  }, []);

  const checkMenuClick = useCallback((e)=>{
    setCheckedMenuItems((prev)=>{
      let newVal = !prev[e.value];
      return {
        ...prev,
        [e.value]: newVal,
      };
    });
  }, []);


  useEffect(()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.DATAGRID_CHANGED, (isDirty)=>{
      setDisableButton('save-data', !isDirty);
    });
    eventBus.registerListener(QUERY_TOOL_EVENTS.SELECTED_ROWS_COLS_CELL_CHANGED, (rows, cols, range, cell)=>{
      setDisableButton('delete-rows', !rows);
      setDisableButton('copy-rows', (!rows && !cols && !cell && !range));
    });
  }, []);

  useEffect(()=>{
    setDisableButton('save-result', (totalRowCount||0) < 1);
  }, [totalRowCount]);

  useEffect(()=>{
    // Seed the "Copy with headers" toggle default from the user preference.
    setCheckedMenuItems((prev)=>({
      ...prev,
      copy_with_headers: queryToolPref.copy_column_headers,
    }));
  }, [queryToolPref.copy_column_headers]);

  useEffect(()=>{
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_COPY_DATA, copyData);
    return ()=>eventBus.deregisterListener(QUERY_TOOL_EVENTS.TRIGGER_COPY_DATA, copyData);
  }, [checkedMenuItems['copy_with_headers']]);

  const FIXED_PREF = {
    copy: {
      'control': true,
      ctrl_is_meta: true,
      'shift': false,
      'alt': false,
      'key': {
        'key_code': 67,
        'char': 'C',
      },
    },
  };

  useKeyboardShortcuts([
    {
      shortcut: queryToolPref.btn_add_row,
      options: {
        callback: ()=>{canInsert && addRow();}
      }
    },
    {
      shortcut: queryToolPref.btn_paste_row,
      options: {
        callback: ()=>{canInsert && pasteRows();}
      }
    },
    {
      shortcut: queryToolPref.btn_delete_row,
      options: {
        callback: ()=>{!(buttonsDisabled['delete-rows'] || !canEdit) && deleteRows();}
      }
    },
    {
      shortcut: queryToolPref.save_data,
      options: {
        callback: ()=>{!buttonsDisabled['save-data'] && saveData();}
      }
    },
    {
      shortcut: queryToolPref.download_results,
      options: {
        callback: (e)=>{
          if (!buttonsDisabled['save-result']) {
            e.preventDefault();
            downloadResult();
          }
        }
      }
    },
  ], queryToolCtx.mainContainerRef);

  const copyDisabled = Boolean(buttonsDisabled['copy-rows']||(allRowsSelect=='ALL' && queryToolCtx.server_cursor));

  const clearSelection = ()=>{
    eventBus.fireEvent(QUERY_TOOL_EVENTS.CLEAR_ROWS_SELECTED);
  };

  return (
    <>
      <StyledDiv>
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center',
            gap: '4px'
          }}>
          <PgButtonGroup size="small">
            <PgIconButton title={gettext('Add row')} icon={<PlaylistAddRoundedIcon style={{height: 'unset'}}/>}
              shortcut={queryToolPref.btn_add_row} disabled={!canInsert} onClick={addRow} />
            <PgIconButton title={gettext('Copy')} icon={<FileCopyRoundedIcon />}
              shortcut={FIXED_PREF.copy} disabled={copyDisabled} onClick={copyData} />
            <PgIconButton title={gettext('Copy options')} icon={<KeyboardArrowDownIcon />} splitButton
              name="menu-copyheader" ref={copyMenuRef} onClick={openMenu} />
            <PgIconButton title={gettext('Paste')} icon={<PasteIcon />}
              shortcut={queryToolPref.btn_paste_row} disabled={!canInsert} onClick={pasteRows} />
            <PgIconButton title={gettext('Paste options')} icon={<KeyboardArrowDownIcon />} splitButton
              name="menu-pasteoptions" ref={pasetMenuRef} onClick={openMenu} />
            <PgIconButton title={gettext('Delete')} icon={<DeleteRoundedIcon />}
              shortcut={queryToolPref.btn_delete_row} disabled={buttonsDisabled['delete-rows'] || !canEdit} onClick={deleteRows} />
          </PgButtonGroup>
          <PgButtonGroup size="small">
            <PgIconButton title={gettext('Save Data Changes')} icon={<SaveDataIcon />}
              shortcut={queryToolPref.save_data} disabled={buttonsDisabled['save-data'] || !canEdit} onClick={saveData}/>
          </PgButtonGroup>
          <PgButtonGroup size="small">
            <PgIconButton title={gettext('Save results to file')} icon={<GetAppRoundedIcon />}
              onClick={()=>downloadResult(DEFAULT_RESULT_DOWNLOAD_FORMAT)} shortcut={queryToolPref.download_results}
              disabled={buttonsDisabled['save-result']} />
            <PgIconButton title={gettext('Save results options')} icon={<KeyboardArrowDownIcon />} splitButton
              name="menu-downloadoptions" ref={downloadMenuRef} onClick={openMenu}
              disabled={buttonsDisabled['save-result']} />
          </PgButtonGroup>
          <PgButtonGroup size="small">
            <PgIconButton title={gettext('Graph Visualiser')} icon={<TimelineRoundedIcon />}
              onClick={showGraphVisualiser} disabled={buttonsDisabled['save-result']} />
          </PgButtonGroup>
          <PgButtonGroup size="small">
            {/* Stays enabled while on, so that the view can be left even with no rows. */}
            <PgIconButton title={gettext('Single Record View')} icon={<RecordViewIcon />}
              onClick={onRecordViewToggle} color={recordView ? 'primary' : 'default'} aria-pressed={Boolean(recordView)}
              disabled={!recordView && buttonsDisabled['save-result']} />
          </PgButtonGroup>
          {query &&
          <>
            <PgButtonGroup size="small">
              <PgIconButton title={gettext('SQL query of data')} icon={<SQLQueryIcon />}
                ref={dataOutputQueryBtnRef} aria-haspopup="dialog" aria-expanded={dataOutputQueryBtn}
                onClick={()=>{setDataOutputQueryBtn(prev=>!prev);}} disabled={!query} id='sql-query'/>
            </PgButtonGroup>
            { dataOutputQueryBtn && <ShowDataOutputQueryPopup query={query} anchorRef={dataOutputQueryBtnRef}
              onClose={()=>setDataOutputQueryBtn(false)} />}
          </>
          }
          {
            allRowsSelect == 'PAGE' && totalRowCount > pagination.page_size && (
              <div>
                <span>{gettext('All rows on this page are selected.')}</span>
                <PgButtonGroup size="small">
                  <DefaultButton onClick={()=>eventBus.fireEvent(QUERY_TOOL_EVENTS.ALL_ROWS_SELECTED)}>Select All {totalRowCount} Rows</DefaultButton>
                </PgButtonGroup>
              </div>
            )
          }
          {
            allRowsSelect == 'ALL' && (
              <div>
                <span>{gettext('All %s rows are selected.', totalRowCount)}</span>
                <PgButtonGroup size="small">
                  <DefaultButton onClick={clearSelection}>{gettext('Clear Selection')}</DefaultButton>
                </PgButtonGroup>
              </div>
            )
          }
        </Box>
        {totalRowCount > 0 &&
        <Box>
          <PaginationInputs key={JSON.stringify(pagination)} pagination={pagination} totalRowCount={totalRowCount} clearSelection={clearSelection} serverCursor={queryToolCtx.server_cursor}/>
        </Box>}
      </StyledDiv>
      <PgMenu
        anchorRef={copyMenuRef}
        open={menuOpenId=='menu-copyheader'}
        onClose={handleMenuClose}
        label={gettext('Copy Options Menu')}
      >
        <PgMenuItem hasCheck value="copy_with_headers" checked={checkedMenuItems['copy_with_headers']} onClick={checkMenuClick}>{gettext('Copy with headers')}</PgMenuItem>
        <PgMenuItem disabled={copyDisabled} onClick={copyDataAsMarkdown}>{gettext('Copy as Markdown')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={pasetMenuRef}
        open={menuOpenId=='menu-pasteoptions'}
        onClose={handleMenuClose}
        label={gettext('Paste Options Menu')}
      >
        <PgMenuItem hasCheck value="paste_with_serials" checked={checkedMenuItems['paste_with_serials']} onClick={checkMenuClick}>{gettext('Paste with SERIAL/IDENTITY values?')}</PgMenuItem>
      </PgMenu>
      <PgMenu
        anchorRef={downloadMenuRef}
        open={menuOpenId=='menu-downloadoptions'}
        onClose={handleMenuClose}
        label={gettext('Save Results Options Menu')}
      >
        <PgMenuItem onClick={()=>downloadResult(RESULT_DOWNLOAD_FORMATS.CSV)}>{gettext('Save as CSV/Text')}</PgMenuItem>
        <PgMenuItem onClick={()=>downloadResult(RESULT_DOWNLOAD_FORMATS.JSON)}>{gettext('Save as JSON')}</PgMenuItem>
        <PgMenuItem onClick={()=>downloadResult(RESULT_DOWNLOAD_FORMATS.XML)}>{gettext('Save as XML')}</PgMenuItem>
      </PgMenu>
    </>
  );
}

ResultSetToolbar.propTypes = {
  query: PropTypes.string,
  canEdit: PropTypes.bool,
  canInsert: PropTypes.bool,
  totalRowCount: PropTypes.number,
  allRowsSelect: PropTypes.string,
  pagination: PropTypes.object,
  recordView: PropTypes.bool,
  onRecordViewToggle: PropTypes.func,
};
