/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import { useEffect, useMemo, useRef, useState } from 'react';
import { styled } from '@mui/material/styles';
import { Box, Checkbox, FormControlLabel } from '@mui/material';
import _ from 'lodash';
import PropTypes from 'prop-types';
import gettext from 'sources/gettext';
import FirstPageRoundedIcon from '@mui/icons-material/FirstPageRounded';
import ChevronLeftRoundedIcon from '@mui/icons-material/ChevronLeftRounded';
import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded';
import LastPageRoundedIcon from '@mui/icons-material/LastPageRounded';
import { PgButtonGroup, PgIconButton } from '../../../../../../static/js/components/Buttons';
import { SearchInputText, SEARCH_INPUT_SIZE } from '../../../../../../static/js/components/SearchInputText';
import EmptyPanelMessage from '../../../../../../static/js/components/EmptyPanelMessage';
import { getGridSizes } from '../QueryToolDataGrid';
import { BINARY_PLACEHOLDER } from '../QueryToolDataGrid/Formatters';
import { prettifyJSONString, prettifyJSONValue } from '../QueryToolDataGrid/json_utils';

const StyledBox = styled('div')(({theme})=>({
  display: 'flex',
  flexDirection: 'column',
  height: '100%',
  outline: 'none',
  '& .RecordView-toolbar': {
    display: 'flex',
    alignItems: 'center',
    gap: '4px',
    padding: '2px 4px',
    ...theme.mixins.panelBorder.bottom,
    '& .MuiFormControlLabel-root': {
      marginLeft: '4px',
      marginRight: 0,
      whiteSpace: 'nowrap',
    },
    '& .MuiCheckbox-root': {
      padding: '2px',
    },
  },
  '& .RecordView-status': {
    whiteSpace: 'nowrap',
    padding: '0 4px',
  },
  '& .RecordView-deletedLabel': {
    whiteSpace: 'nowrap',
    color: theme.palette.error.main,
  },
  '& .RecordView-body': {
    flexGrow: 1,
    minHeight: 0,
    overflow: 'auto',
  },
  '& table': {
    borderSpacing: 0,
    width: '100%',
  },
  '& th, & td': {
    padding: '3px 6px',
    textAlign: 'left',
    verticalAlign: 'top',
    borderBottom: '1px solid ' + theme.otherVars.borderColor,
  },
  '& th': {
    position: 'sticky',
    top: 0,
    zIndex: 1,
    backgroundColor: theme.palette.grey[600],
  },
  '& td': {
    userSelect: 'text',
  },
  '& .RecordView-colName': {
    width: '1%',
    whiteSpace: 'nowrap',
    backgroundColor: theme.palette.grey[600],
    borderRight: '1px solid ' + theme.otherVars.borderColor,
    '& .RecordView-name': {
      fontWeight: 'bold',
    },
    '& .RecordView-type': {
      marginLeft: '8px',
      opacity: 0.8,
    },
  },
  '& .RecordView-value, & .RecordView-comment': {
    whiteSpace: 'pre-wrap',
    wordBreak: 'break-word',
  },
  '& .RecordView-comment': {
    width: '30%',
    borderLeft: '1px solid ' + theme.otherVars.borderColor,
  },
  '& .RecordView-editedValue': {
    fontWeight: 'bold',
  },
  '& .RecordView-mutedValue': {
    opacity: theme.palette.action.disabledOpacity,
  },
  '& .RecordView-deletedRow .RecordView-value': {
    textDecoration: 'line-through',
  },
}));

// Longer values are cut, as rendering them would block the browser.
export const MAX_VALUE_LENGTH = 100000;

// Unlike the grid formatters, line breaks and long values are shown here; that
// is the point of looking at a single record.
export function formatRecordValue(value, column) {
  if(_.isUndefined(value) && column.has_default_val) {
    return {text: '[default]', muted: true};
  }
  if(_.isUndefined(value) || _.isNull(value)) {
    return {text: '[null]', muted: true};
  }
  if(column.cell == 'binary' && value === BINARY_PLACEHOLDER) {
    return {text: `[${value}]`, muted: true};
  }
  let text = _.isObject(value) ? prettifyJSONValue(value) : value.toString();
  if(column.cell == 'Json' && _.isString(value) && text.length <= MAX_VALUE_LENGTH) {
    try {
      text = prettifyJSONString(value);
    } catch {
      // Not parsable, show it as it is.
    }
  }
  if(text.length > MAX_VALUE_LENGTH) {
    return {text: text.substring(0, MAX_VALUE_LENGTH) + '\u2026', muted: false, fullLength: text.length};
  }
  return {text, muted: false};
}

export function RecordView({rows, columns, rowIdx, onRowIdxChange, startRowNum, dataChangeStore, rowKeyGetter,
  columnComments, columnCommentsFailed, showComments, onShowCommentsChange, fontScale}) {
  const [filterText, setFilterText] = useState('');
  const containerRef = useRef();
  const row = rows[rowIdx];

  // Formatting can be costly for big JSON values, so don't repeat it when only
  // the filter or the comments change.
  const fields = useMemo(()=>(
    row ? columns.map((col)=>({col, ...formatRecordValue(Object.hasOwn(row, col.key) ? row[col.key] : undefined, col)})) : []
  ), [row, columns]);

  const search = filterText.trim().toLowerCase();
  const visibleFields = search ?
    fields.filter(({col})=>col.display_name.toLowerCase().includes(search)) : fields;

  useEffect(()=>{
    // Take the focus so that the arrow keys work straight away.
    containerRef.current?.focus({preventScroll: true});
  }, []);

  if(!row) {
    return <EmptyPanelMessage text={gettext('No rows to display.')}/>;
  }

  const lastIdx = rows.length - 1;
  const goTo = (idx)=>{
    const newIdx = Math.min(Math.max(idx, 0), lastIdx);
    if(newIdx == rowIdx) {
      return;
    }
    onRowIdxChange(newIdx);
    if(newIdx == 0 || newIdx == lastIdx) {
      // The clicked button gets disabled and would lose the focus, which would
      // stop the arrow keys from working.
      containerRef.current?.focus({preventScroll: true});
    }
  };

  let commentHeader = gettext('Comment');
  if(columnCommentsFailed) {
    commentHeader = gettext('Comment (could not be loaded)');
  } else if(!columnComments) {
    commentHeader = gettext('Comment (loading...)');
  }

  const rowKey = rowKeyGetter(row);
  const isAdded = rowKey in (dataChangeStore?.added || {});
  const isDeleted = rowKey in (dataChangeStore?.deleted || {});
  const updatedData = dataChangeStore?.updated?.[rowKey]?.data || {};

  const onKeyDown = (e)=>{
    // Leave the filter box and browser shortcuts like Alt+Left alone.
    if(e.target.matches('input:not([type="checkbox"])') || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) {
      return;
    }
    if(e.key == 'ArrowLeft') {
      e.preventDefault();
      goTo(rowIdx - 1);
    } else if(e.key == 'ArrowRight') {
      e.preventDefault();
      goTo(rowIdx + 1);
    }
  };

  return (
    <StyledBox ref={containerRef} tabIndex="0" onKeyDown={onKeyDown} data-test="record-view">
      <Box className='RecordView-toolbar'>
        <PgButtonGroup size="small">
          <PgIconButton title={gettext('First row')} icon={<FirstPageRoundedIcon />}
            disabled={rowIdx <= 0} onClick={()=>goTo(0)} />
          <PgIconButton title={gettext('Previous row (Left arrow)')} icon={<ChevronLeftRoundedIcon />}
            disabled={rowIdx <= 0} onClick={()=>goTo(rowIdx - 1)} />
          <PgIconButton title={gettext('Next row (Right arrow)')} icon={<ChevronRightRoundedIcon />}
            disabled={rowIdx >= lastIdx} onClick={()=>goTo(rowIdx + 1)} />
          <PgIconButton title={gettext('Last row')} icon={<LastPageRoundedIcon />}
            disabled={rowIdx >= lastIdx} onClick={()=>goTo(lastIdx)} />
        </PgButtonGroup>
        <span className='RecordView-status'>
          {gettext('Row %s (%s of %s on this page)', rowIdx + (startRowNum ?? 1), rowIdx + 1, rows.length)}
        </span>
        {isAdded && <span className='RecordView-status'>{gettext('New row')}</span>}
        {isDeleted && <span className='RecordView-deletedLabel'>{gettext('Marked for deletion')}</span>}
        <FormControlLabel
          control={<Checkbox size="small" checked={showComments}
            onChange={(e)=>onShowCommentsChange(e.target.checked)} />}
          label={gettext('Show comments')}
        />
        <Box sx={{marginLeft: 'auto', width: '250px'}}>
          <SearchInputText searchText={filterText} onChange={setFilterText}
            placeholder={gettext('Filter columns')} size={SEARCH_INPUT_SIZE.FULL} />
        </Box>
      </Box>
      <Box className='RecordView-body' style={{fontSize: `${getGridSizes(fontScale).fontSize}px`}}>
        <table className={isDeleted ? 'RecordView-deletedRow' : ''}>
          <thead>
            <tr>
              <th>{gettext('Column')}</th>
              <th>{gettext('Value')}</th>
              {showComments && <th>{commentHeader}</th>}
            </tr>
          </thead>
          <tbody>
            {visibleFields.map(({col, text, muted, fullLength})=>{
              const isEdited = isAdded || Object.hasOwn(updatedData, col.key);
              const valueClasses = ['RecordView-value'];
              if(isEdited) {
                valueClasses.push('RecordView-editedValue');
              }
              if(muted) {
                valueClasses.push('RecordView-mutedValue');
              }
              return (
                <tr key={col.key}>
                  <td className='RecordView-colName'>
                    <span className='RecordView-name'>{col.display_name}</span>
                    <span className='RecordView-type'>{col.display_type}</span>
                  </td>
                  <td className={valueClasses.join(' ')}>
                    {text}
                    {fullLength && <div className='RecordView-mutedValue'>
                      {gettext('Showing the first %s of %s characters.', MAX_VALUE_LENGTH, fullLength)}
                    </div>}
                  </td>
                  {showComments && <td className='RecordView-comment'>{Object.hasOwn(columnComments ?? {}, col.key) && columnComments[col.key]}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
      </Box>
    </StyledBox>
  );
}

RecordView.propTypes = {
  rows: PropTypes.array,
  columns: PropTypes.array,
  rowIdx: PropTypes.number,
  onRowIdxChange: PropTypes.func,
  startRowNum: PropTypes.number,
  dataChangeStore: PropTypes.object,
  rowKeyGetter: PropTypes.func,
  columnComments: PropTypes.object,
  columnCommentsFailed: PropTypes.bool,
  showComments: PropTypes.bool,
  onShowCommentsChange: PropTypes.func,
  fontScale: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
};
