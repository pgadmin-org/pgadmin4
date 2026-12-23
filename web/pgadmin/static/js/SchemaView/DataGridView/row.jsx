/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { useContext, useMemo, useRef, useState } from 'react';
import Draggable from 'react-draggable';
import { evalFunc } from 'sources/utils';

import { flexRender } from '@tanstack/react-table';

import {
  PgReactTableCell, PgReactTableRowContent, PgReactTableRowExpandContent,
} from 'sources/components/PgReactTableStyled';

import { SchemaStateContext } from '../SchemaState';
import {
  useFieldOptions, useFieldValue, useSchemaStateSubscriber
} from '../hooks';

import { DataGridContext, DataGridRowContext } from './context';


export function DataGridRow({row, isResizing}) {
  const schemaState = useContext(SchemaStateContext);

  const { accessPath, options, features } = useContext(
    DataGridContext
  );
  const rowId = row.index;
  const rowAccessPath = schemaState.accessPath(accessPath, rowId);
  const rowOptions = useFieldOptions(rowAccessPath, schemaState);
  const rowRef = useRef(null);

  /*
   * A column can decide how a cell is shown from the row's own values (for
   * example, masking the value of a secret option). The row must then follow
   * the row's values too, or the tooltip of the cell keeps the old decision.
   */
  const [, setKey] = useState(0);
  const subscriberManager = useSchemaStateSubscriber(setKey);
  const hasRowDrivenCell = row?.getVisibleCells().some(
    (cell) => typeof cell.column.columnDef?.field?.cell == 'function'
  );
  const rowValue = useFieldValue(
    rowAccessPath, schemaState, hasRowDrivenCell ? subscriberManager : null
  );
  const maskedCells = (row?.getVisibleCells() || []).map((cell) => (
    evalFunc(
      null, cell.column.columnDef?.field?.cell, rowValue ?? row.original
    )?.cell === 'password'
  ));

  /*
   * Memoize the row to avoid unnecessary re-render. If table data changes,
   * then react-table re-renders the complete tables.
   *
   * We can avoid re-render by if row data has not changed.
   */
  let classList = [];
  let attributes = {};
  let expandedRowContents = [];

  features.current?.onRow({
    index: rowId, row, rowRef, classList, attributes, expandedRowContents,
    rowOptions, tableOptions: options
  });

  let depsMap = [
    rowId, row?.getIsExpanded(), isResizing, expandedRowContents.length,
    maskedCells.join(',')
  ];

  return useMemo(() => (
    !row ? <></> :
      <DataGridRowContext.Provider value={{ rowAccessPath, row }}>
        <Draggable nodeRef={rowRef} disabled>
          <PgReactTableRowContent ref={rowRef}
            className={classList.join[' ']}
            data-test='data-table-row' style={{position: 'initial'}}
            {...attributes}
          >
            {
              row?.getVisibleCells().map((cell, cellIdx) => {
                const columnDef = cell.column.columnDef;
                const content = flexRender(
                  columnDef.cell, {
                    key: columnDef.cell?.type ?? columnDef.id,
                    row: row,
                    getValue: () => cell.getValue(),
                  }
                );
                return (
                  <PgReactTableCell cell={cell} row={row} key={cell.id}
                    disableTooltip={maskedCells[cellIdx]}>
                    {content}
                  </PgReactTableCell>
                );
              })
            }
            <div className='hover-overlay'></div>
          </PgReactTableRowContent>
        </Draggable>
        {
          expandedRowContents.length ?
            <PgReactTableRowExpandContent
              row={row} key={`expanded-row-${row?.id}`}>
              {expandedRowContents}
            </PgReactTableRowExpandContent> : <></>
        }
      </DataGridRowContext.Provider>
  ), [...depsMap]);
}
