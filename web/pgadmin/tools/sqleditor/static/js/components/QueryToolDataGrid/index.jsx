/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import { Box } from '@mui/material';
import { styled } from '@mui/material/styles';
import _ from 'lodash';
import React, {useState, useEffect, useContext, useRef, useLayoutEffect, useMemo, useCallback} from 'react';
import {Row, useRowSelection, useHeaderRowSelection} from 'react-data-grid';
import LockIcon from '@mui/icons-material/Lock';
import EditIcon from '@mui/icons-material/Edit';
import { QUERY_TOOL_EVENTS } from '../QueryToolConstants';
import * as Editors from './Editors';
import * as Formatters from './Formatters';
import { PgIconButton } from '../../../../../../static/js/components/Buttons';
import MapIcon from '@mui/icons-material/Map';
import { QueryToolEventsContext } from '../QueryToolComponent';
import PropTypes from 'prop-types';
import gettext from 'sources/gettext';
import PgReactDataGrid from '../../../../../../static/js/components/PgReactDataGrid';
import { isMac } from '../../../../../../static/js/keyboard_shortcuts';

export const ROWNUM_KEY = '$_pgadmin_rownum_key_$';
export const GRID_ROW_SELECT_KEY = '$_pgadmin_gridrowselect_key_$';

/* The results grid's sizes at the default font size. */
const BASE_FONT_SIZE = 12;
const BASE_HEADER_LINE_HEIGHT = 16;
const BASE_ROW_HEIGHT = 25;
const BASE_HEADER_ROW_HEIGHT = 40;
/* The column header's vertical padding (3px each side), its 1px bottom
 * border and a pixel to spare, none of which scale with the font.
 */
const HEADER_FIXED_HEIGHT = 8;

/* Scale the grid's font size, header line height and row heights by the
 * results grid font size preference, a multiple of the default size. An
 * empty or invalid value keeps the default sizes.
 */
export function getGridSizes(fontScale) {
  let scale = Math.round(parseFloat(fontScale) * 100) / 100;
  if(!(scale > 0)) {
    scale = 1;
  }
  const headerLineHeight = BASE_HEADER_LINE_HEIGHT * scale;
  return {
    fontSize: BASE_FONT_SIZE * scale,
    headerLineHeight: headerLineHeight,
    rowHeight: Math.round(BASE_ROW_HEIGHT * scale),
    /* The header shows two lines (column name and type), which must still
     * fit when the font is made smaller than the default.
     */
    headerRowHeight: Math.max(Math.round(BASE_HEADER_ROW_HEIGHT * scale),
      Math.ceil(2 * headerLineHeight + HEADER_FIXED_HEIGHT)),
  };
}

const StyledPgReactDataGrid = styled(PgReactDataGrid)(({stripedRows, headerLineHeight, theme})=>({
  '& .QueryTool-columnHeader': {
    padding: '3px 6px',
    height: '100%',
    display: 'flex',
    lineHeight: `${headerLineHeight ?? BASE_HEADER_LINE_HEIGHT}px`,
    alignItems: 'center',
    fontWeight: 'normal',
    '& .QueryTool-columnName': {
      fontWeight: 'bold',
    },
    backgroundColor: theme.palette.grey[600],
  },
  '& .QueryTool-editedCell': {
    fontWeight: 'bold',
  },
  '& .QueryTool-deletedRow': {
    '&:before': {
      content: '" "',
      position: 'absolute',
      top: '50%',
      left: 0,
      borderTop: '1px solid ' + theme.palette.error.main,
      width: '100%',
    }
  },
  '& .QueryTool-rowNumCell': {
    padding: '0px 8px',
    color: 'inherit',
  },
  '& .QueryTool-colHeaderSelected': {
    outlineColor: theme.palette.primary.main,
    backgroundColor: theme.palette.primary.main,
    color: theme.palette.primary.contrastText,
  },
  '& .QueryTool-colSelected': {
    outlineColor: theme.palette.primary.main,
    backgroundColor: theme.palette.primary.light,
    color: theme.otherVars.qtDatagridSelectFg,
  },
  ... (stripedRows && {'& .rdg-row.rdg-row-even': {
    backgroundColor: theme.palette.grey[400],
  }}),
  '& .rdg-row': {
    '& .rdg-cell:nth-of-type(1)': {
      backgroundColor: theme.palette.grey[600] + '!important',
    },
    '&[aria-selected="true"] .rdg-cell:nth-of-type(1)': {
      backgroundColor: theme.palette.primary.main + '!important',
      color: theme.palette.primary.contrastText,
    }
  },
  '& .rdg-header-row': {
    '& .rdg-cell:nth-of-type(1)': {
      backgroundColor: theme.palette.grey[600]
    },
  },
}));

export const RowInfoContext = React.createContext();
export const DataGridExtrasContext = React.createContext();

function CustomRow(props) {
  const rowRef = useRef();
  const dataGridExtras = useContext(DataGridExtrasContext);

  const rowInfoValue = useMemo(()=>({
    getCellElement: (colIdx)=>{
      return rowRef.current?.querySelector(`.rdg-cell[aria-colindex="${colIdx+1}"]`);
    }
  }), [props.rowIdx]);

  if(!props.isRowSelected && props.activeCellIdx > 0) {
    const activeColumn = props.mapViewportColumns(props.activeCellIdx, {type: 'ROW', row: props.row},
      (column, isCellActive)=>(isCellActive ? column : undefined)).find(Boolean);
    dataGridExtras.onSelectedCellChange?.([props.row, activeColumn]);
  } else if(props.activeCellIdx == 0) {
    dataGridExtras.onSelectedCellChange?.(null);
  }
  /* Enter on a cell opens its editor in the grid's onCellKeyDown */
  const handleKeyDown = (e)=>{
    if (e.target.role == 'gridcell') dataGridExtras.handleShortcuts(e);
  };
  return (
    <RowInfoContext.Provider value={rowInfoValue}>
      <Row ref={rowRef} onKeyDown={handleKeyDown} {...props} />
    </RowInfoContext.Provider>
  );
}

CustomRow.propTypes = {
  rowIdx: PropTypes.number,
  isRowSelected: PropTypes.bool,
  activeCellIdx: PropTypes.number,
  row: PropTypes.object,
  mapViewportColumns: PropTypes.func,
};

function SelectAllHeaderRenderer({isCellSelected}) {
  const {isRowSelected, onRowSelectionChange} = useHeaderRowSelection();
  const cellRef = useRef();
  const eventBus = useContext(QueryToolEventsContext);
  const dataGridExtras = useContext(DataGridExtrasContext);
  const onClick = ()=>{
    onRowSelectionChange({ type: 'HEADER', checked: !isRowSelected });
    eventBus.fireEvent(QUERY_TOOL_EVENTS.ALL_PAGE_ROWS_SELECTED, !isRowSelected);
  };

  useLayoutEffect(() => {
    if (!isCellSelected) return;
    cellRef.current?.focus({ preventScroll: true });
  }, [isCellSelected]);

  useEffect(()=>{
    const unregClear = eventBus.registerListener(QUERY_TOOL_EVENTS.CLEAR_ROWS_SELECTED, ()=>{
      onRowSelectionChange({ type: 'HEADER', checked: false });
    });
    return ()=>{
      unregClear();
    };
  }, []);

  useEffect(()=>{
    const unregSelect = eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SELECT_ALL, ()=>!isRowSelected && onClick());
    return unregSelect;
  }, [isRowSelected]);

  return <div ref={cellRef} style={{width: '100%', height: '100%'}} onClick={onClick}
    tabIndex="0" onKeyDown={(e)=>dataGridExtras.handleShortcuts(e, true)}></div>;
}
SelectAllHeaderRenderer.propTypes = {
  isCellSelected: PropTypes.bool,
};

function SelectableHeaderRenderer({column, isSelected, onColumnSelected, isCellSelected}) {
  const cellRef = useRef();
  const eventBus = useContext(QueryToolEventsContext);
  const dataGridExtras = useContext(DataGridExtrasContext);

  if(isCellSelected) {
    dataGridExtras.onSelectedCellChange?.(null);
  }

  const onClick = (e)=>{
    onColumnSelected(column.idx, isSelected, (e.nativeEvent).shiftKey);
  };

  useLayoutEffect(() => {
    if (!isCellSelected) return;
    cellRef.current?.focus({ preventScroll: true });
  }, [isCellSelected]);

  return (
    <Box ref={cellRef} className={'QueryTool-columnHeader ' + (isSelected ? 'QueryTool-colHeaderSelected' : null)} onClick={onClick} tabIndex="0"
      onKeyDown={(e)=>dataGridExtras.handleShortcuts(e, true)} data-column-key={column.key}>
      {(column.column_type_internal == 'geometry' || column.column_type_internal == 'geography') &&
      <Box>
        <PgIconButton title={gettext('View all geometries in this column')} icon={<MapIcon data-label="MapIcon"/>} size="small" style={{marginRight: '0.25rem'}} onClick={(e)=>{
          e.stopPropagation();
          eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_RENDER_GEOMETRIES, column);
        }}/>
      </Box>}
      <Box sx={{
        marginRight: 'auto'
      }}>
        <span className='QueryTool-columnName'>{column.display_name}</span><br/>
        <span>{column.display_type}</span>
      </Box>
      <Box sx={{
        marginLeft: '4px'
      }}>{column.can_edit ?
          <EditIcon fontSize="small" style={{fontSize: '0.875rem'}} data-label="EditIcon"/>:
          <LockIcon fontSize="small" style={{fontSize: '0.875rem'}} data-label="LockIcon"/>
        }</Box>
    </Box>
  );
}
SelectableHeaderRenderer.propTypes = {
  column: PropTypes.object,
  isSelected: PropTypes.bool,
  onColumnSelected: PropTypes.func,
  isCellSelected: PropTypes.bool,
};

/* react-data-grid calls renderCell, renderEditCell and renderHeaderCell as
 * plain functions, and its compiled components memoise those calls, so a
 * renderer that calls hooks directly loses them on some renders and React
 * throws "Rendered fewer hooks than expected". Render such components as
 * elements instead, as react-data-grid's own SelectColumn does.
 */
function asRenderer(Component) {
  const render = (props)=><Component {...props} />;
  return render;
}

/* An editor that renders into the document body stays on screen when the grid
 * is hidden, so cancel it then.
 */
function asPopupEditor(Editor) {
  const PopupEditor = (props)=>{
    const {hidden} = useContext(DataGridExtrasContext);
    useEffect(()=>{
      hidden && props.onClose(false, false);
    }, [hidden]);
    return hidden ? null : <Editor {...props} />;
  };
  PopupEditor.propTypes = {
    onClose: PropTypes.func,
  };
  return asRenderer(PopupEditor);
}

const renderers = {
  TextFormatter: asRenderer(Formatters.TextFormatter),
  NumberFormatter: asRenderer(Formatters.NumberFormatter),
  BinaryFormatter: asRenderer(Formatters.BinaryFormatter),
  TextEditor: asPopupEditor(Editors.TextEditor),
  NumberEditor: asRenderer(Editors.NumberEditor),
  CheckboxEditor: asRenderer(Editors.CheckboxEditor),
  JsonTextEditor: asPopupEditor(Editors.JsonTextEditor),
  SelectAllHeaderRenderer: asRenderer(SelectAllHeaderRenderer),
};

function setEditorFormatter(col) {
  // If grid is editable then add editor else make it readonly
  if (col.cell == 'oid' && col.name == 'oid') {
    col.renderEditCell = null;
    col.renderCell = renderers.TextFormatter;
  } else if (col.cell == 'Json') {
    col.renderEditCell = renderers.JsonTextEditor;
    col.renderCell = renderers.TextFormatter;
  } else if (['number', 'oid'].indexOf(col.cell) != -1 || ['xid', 'real'].indexOf(col.type) != -1) {
    col.renderCell = renderers.NumberFormatter;
    col.renderEditCell = renderers.NumberEditor;
  } else if (col.cell == 'boolean') {
    col.renderEditCell = renderers.CheckboxEditor;
    col.renderCell = renderers.TextFormatter;
  } else if (col.cell == 'binary') {
    // We do not support editing binary data in SQL editor and data grid.
    col.renderEditCell = null;
    col.renderCell = renderers.BinaryFormatter;
  } else {
    col.renderEditCell = renderers.TextEditor;
    col.renderCell = renderers.TextFormatter;
  }
}

function cellClassGetter(col, isSelected, dataChangeStore, rowKeyGetter){
  return (row)=>{
    let cellClasses = [];
    if(dataChangeStore && rowKeyGetter) {
      if(rowKeyGetter(row) in (dataChangeStore?.updated || {})
        && !_.isUndefined(dataChangeStore?.updated[rowKeyGetter(row)]?.data[col.key])
        || rowKeyGetter(row) in (dataChangeStore?.added || {})
      ) {
        cellClasses.push('QueryTool-editedCell');
      }
      if(rowKeyGetter(row) in (dataChangeStore?.deleted || {})) {
        cellClasses.push('QueryTool-deletedRow');
      }
    }
    if(isSelected) {
      cellClasses.push('QueryTool-colSelected');
    }
    return cellClasses.join(' ');
  };
}

function initialiseColumns(columns, rows, totalRowCount, columnWidthBy, maxColumnDataDisplayLength, fontSize) {
  let retColumns = [
    ...columns,
  ];
  const canvas = document.createElement('canvas');
  const canvasContext = canvas.getContext('2d');
  const bodyStyle = window.getComputedStyle(document.body);
  canvasContext.font = `${fontSize}px ${bodyStyle.fontFamily || 'Roboto'}`;
  const measureText = getTextMeasurer(canvasContext, parseFloat(bodyStyle.letterSpacing));

  for(const col of retColumns) {
    col.width = getColumnWidth(col, rows, measureText, columnWidthBy, maxColumnDataDisplayLength);
    col.resizable = true;
    col.editorOptions = {
      commitOnOutsideClick: false,
    };
    setEditorFormatter(col);
  }

  let rowNumWidth = measureText((totalRowCount||'').toString());
  /* padding 8 on both sides*/
  rowNumWidth += 16;
  let rowNumCol = {
    key: ROWNUM_KEY, name: '', frozen: true, enableResizing: false,
    minWidth: 45, width: rowNumWidth,
  };
  rowNumCol.cellClass = cellClassGetter(rowNumCol);
  retColumns.unshift(rowNumCol);
  canvas.remove();
  return retColumns;
}
function RowNumColFormatter({row, rowKeyGetter, rowIdx, dataChangeStore, onSelectedColumnsChange}) {
  const {isRowSelected, onRowSelectionChange} = useRowSelection();
  const {startRowNum} = useContext(DataGridExtrasContext);

  let rowKey = rowKeyGetter(row);
  let rownum = rowIdx+(startRowNum??1);
  if(rowKey in (dataChangeStore?.added || {})) {
    rownum = rownum+'+';
  } else if(rowKey in (dataChangeStore?.deleted || {})) {
    rownum = rownum+'-';
  }
  return (<div className='QueryTool-rowNumCell' onClick={(e)=>{
    onSelectedColumnsChange(new Set());
    onRowSelectionChange({ type: 'ROW', row: row, checked: !isRowSelected, isShiftClick: (e.nativeEvent).shiftKey});
  }} onKeyDown={()=>{/* already taken care by parent */}}>
    {rownum}
  </div>);
}
RowNumColFormatter.propTypes = {
  row: PropTypes.object,
  rowKeyGetter: PropTypes.func,
  rowIdx: PropTypes.number,
  dataChangeStore: PropTypes.object,
  onSelectedColumnsChange: PropTypes.func,
};

/* Shift + mousedown on a cell extends the selected cell range, but on the
 * row number column shift + click belongs to row selection (handled by
 * RowNumColFormatter). Select the row number cell as a plain click would,
 * so a cell range left over from earlier is cleared rather than kept
 * alongside the selected rows.
 */
export function onCellMouseDown({column, setActivePosition}, e) {
  if(column.key == ROWNUM_KEY && e.shiftKey) {
    e.preventGridDefault();
    setActivePosition();
  }
}

function formatColumns(columns, dataChangeStore, selectedColumns, onColumnSelected, onSelectedColumnsChange, rowKeyGetter) {
  let retColumns = [
    ...columns,
  ];

  const HeaderRenderer = ({column, ...props})=>{
    return <SelectableHeaderRenderer {...props} column={column} isSelected={selectedColumns.has(column.idx)} onColumnSelected={onColumnSelected}/>;
  };
  HeaderRenderer.propTypes = {
    column: PropTypes.object,
  };

  for(const [idx, col] of retColumns.entries()) {
    col.renderHeaderCell = HeaderRenderer;
    col.cellClass = cellClassGetter(col, selectedColumns.has(idx), dataChangeStore, rowKeyGetter);
  }

  let rowNumCol = retColumns[0];
  rowNumCol.renderHeaderCell = renderers.SelectAllHeaderRenderer;
  rowNumCol.renderCell = (props)=>{
    return <RowNumColFormatter {...props} rowKeyGetter={rowKeyGetter} dataChangeStore={dataChangeStore} onSelectedColumnsChange={onSelectedColumnsChange} />;
  };

  return retColumns;
}

/* Return a function giving the width in whole pixels that the grid takes to
 * render a piece of text. The grid inherits the page's letter spacing (the
 * theme gives the body 0.01071em), which canvas measureText leaves out, so it
 * is added for each character. Without it, columns sized by their data came
 * out a few pixels too narrow and clipped the end of the widest value.
 */
export function getTextMeasurer(canvasContext, letterSpacing) {
  const spacing = Number.isFinite(letterSpacing) ? letterSpacing : 0;
  return (text) => Math.ceil(canvasContext.measureText(text).width + [...text].length * spacing);
}

export function getColumnWidth(column, rows, measureText, columnWidthBy, maxColumnDataDisplayLength) {
  const dataWidthReducer = (widest, nextRow) => {
    let value = nextRow[column.key];
    if(_.isNull(value) || _.isUndefined(value)) {
      value = '';
    }
    value = value.toString();
    // If the length of the value is very large then we do not use the entire value and truncate it.
    if (value.length > maxColumnDataDisplayLength) {
      value = `${value.substring(0, maxColumnDataDisplayLength)}`;
    }
    // Characters differ in width, so the longest value is not always the widest.
    return Math.max(widest, measureText(value));
  };

  let columnHeaderLen = column.display_name.length > column.display_type.length ?
    measureText(column.display_name) : measureText(column.display_type);
  /* padding 12,  margin 4, icon-width 15, */
  columnHeaderLen += 15 + 12 + 4;
  if(column.column_type_internal == 'geometry' || column.column_type_internal == 'geography') {
    columnHeaderLen += 40;
  }
  let width = columnHeaderLen;
  if(typeof(columnWidthBy) == 'number') {
    /* padding 16, border 1px */
    width = 16 + rows.reduce(dataWidthReducer, 0) + 1;
    if(width > columnWidthBy && columnWidthBy > 0) {
      width = columnWidthBy;
    }
    if(width < columnHeaderLen) {
      width = columnHeaderLen;
    }
  }

  // If column width is set in window object then use that.
  return window.columnWidths?.[column.display_name] || width;
}

export default function QueryToolDataGrid({columns, rows, totalRowCount, dataChangeStore,
  onSelectedCellChange, selectedColumns, onSelectedColumnsChange, columnWidthBy, startRowNum, maxColumnDataDisplayLength,
  fontScale, rowKeyGetter, hidden=false, ...props}) {
  const [readyColumns, setReadyColumns] = useState([]);
  const gridSizes = useMemo(()=>getGridSizes(fontScale), [fontScale]);
  const [lastSelectedColumn, setLastSelectedColumn] = useState(null);
  const eventBus = useContext(QueryToolEventsContext);
  const onColumnSelected = (columnIdx, isSelected, isShiftClick)=>{
    const newSelectedCols = new Set(selectedColumns);
    const start = isShiftClick && lastSelectedColumn ? Math.min(columnIdx, lastSelectedColumn) : columnIdx;
    const end = isShiftClick && lastSelectedColumn ? Math.max(columnIdx, lastSelectedColumn) : columnIdx;
    for (let i = start; i <= end; i++) {
      if (isSelected) {
        if (newSelectedCols.size == 1 || !isShiftClick) {
          newSelectedCols.delete(i);
        } else{
          newSelectedCols.delete(i+1);
        }
      }
      else {
        newSelectedCols.add(i);
      }
    }

    props.onSelectedRowsChange(new Set());
    setLastSelectedColumn(columnIdx);
    onSelectedColumnsChange(newSelectedCols);
  };

  const onSelectedColumnsChangeWrapped = (arg)=>{
    props.onSelectedRowsChange(new Set());
    onSelectedColumnsChange(arg);
  };

  function handleCopy() {
    eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_COPY_DATA);
  }

  function handleShortcuts(e, withCopy=false) {
    // Handle Copy shortcut Cmd/Ctrl + c
    if((e.ctrlKey || e.metaKey) && e.key !== 'Control' && e.keyCode == 67 && withCopy) {
      e.preventDefault();
      handleCopy();
    }

    // Handle Select All Cmd + A(mac) / Ctrl + a (others)
    if(((isMac() && e.metaKey) || (!isMac() && e.ctrlKey)) && e.key === 'a') {
      e.preventDefault();
      eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SELECT_ALL);
    }
  }

  const renderCustomRow = useCallback((key, props) => {
    return <CustomRow key={key} {...props} />;
  }, []);

  const dataGridExtras = useMemo(()=>({
    onSelectedCellChange, handleShortcuts, startRowNum, hidden
  }), [onSelectedCellChange, hidden]);

  // Save column width to window object on resize
  const handleColumnResize = (column, width) => {
    window.columnWidths = window.columnWidths || {};
    window.columnWidths[column.display_name] = width;
  };

  useEffect(()=>{
    let initCols = initialiseColumns(columns, rows, totalRowCount, columnWidthBy, maxColumnDataDisplayLength, gridSizes.fontSize);
    setReadyColumns(formatColumns(initCols, dataChangeStore, selectedColumns, onColumnSelected, onSelectedColumnsChangeWrapped, rowKeyGetter));
  }, [columns, gridSizes.fontSize]);

  useEffect(()=>{
    setReadyColumns((prevCols)=>{
      return formatColumns(prevCols, dataChangeStore, selectedColumns, onColumnSelected, onSelectedColumnsChangeWrapped, rowKeyGetter);
    });
  }, [dataChangeStore, selectedColumns]);

  return (
    <DataGridExtrasContext.Provider value={dataGridExtras}>
      <StyledPgReactDataGrid
        id="datagrid"
        columns={readyColumns}
        rows={rows}
        style={{fontSize: `${gridSizes.fontSize}px`}}
        headerLineHeight={gridSizes.headerLineHeight}
        headerRowHeight={gridSizes.headerRowHeight}
        rowHeight={gridSizes.rowHeight}
        mincolumnWidthBy={50}
        enableCellSelect={true}
        onColumnResize={handleColumnResize}
        renderers={{
          renderRow: renderCustomRow,
        }}
        getRowKey={rowKeyGetter}
        enableRangeSelection={true}
        rangeLeftBoundaryColIdx={0}
        onCellMouseDown={onCellMouseDown}
        onCellKeyDown={({column, rowIdx, setActivePosition, mode}, e)=>{
          /* Enter should not be propagated to editor and should
          only be used to open the editor */
          if(mode == 'ACTIVE' && column && e.code == 'Enter') {
            e.preventGridDefault();
            e.preventDefault();
            e.stopPropagation();
            setActivePosition({
              idx: column.idx,
              rowIdx
            }, {enableEditor: true});
          }

          // This is needed to prevent Codemirror from triggering copy.
          if(mode == 'ACTIVE' && (e.ctrlKey || e.metaKey) && e.key !== 'Control' && e.keyCode == 67) {
            e.preventDefault();
            e.stopPropagation();
            handleCopy();
          }
        }}
        {...props}
      />
    </DataGridExtrasContext.Provider>
  );
}

QueryToolDataGrid.propTypes = {
  columns: PropTypes.array,
  rows: PropTypes.array,
  totalRowCount: PropTypes.number,
  dataChangeStore: PropTypes.object,
  onSelectedCellChange: PropTypes.func,
  onSelectedRowsChange: PropTypes.func,
  selectedColumns: PropTypes.objectOf(Set),
  onSelectedColumnsChange: PropTypes.func,
  rowKeyGetter: PropTypes.func,
  hidden: PropTypes.bool,
  columnWidthBy: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  startRowNum: PropTypes.number,
  maxColumnDataDisplayLength: PropTypes.number,
  fontScale: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
};
