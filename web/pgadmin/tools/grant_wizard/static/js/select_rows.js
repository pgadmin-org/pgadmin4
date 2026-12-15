/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

const isSelected = (selection, id) => Boolean(selection[id]);

/*
 * The 'Select All Rows' checkbox selects many rows in one go, while a click
 * on a row changes just that row. A schema row grants privileges on the schema
 * itself (for example CREATE), so selecting everything must not silently pick
 * the schemas too. Schemas can still be selected one at a time.
 *
 * prev, next: row selections ({rowId: true}); rows: the table data.
 * Returns the selection to keep.
 */
export function skipSchemasOnSelectAll(prev, next, rows) {
  const added = Object.keys(next).filter(
    (id) => isSelected(next, id) && !isSelected(prev, id)
  );
  if (added.length < 2) {
    return next;
  }

  const addedSchemas = added.filter((id) => rows[id]?.object_type === 'Schema');
  // Nothing but schemas to pick from: keep them, or the checkbox does nothing.
  if (addedSchemas.length === 0 || addedSchemas.length === added.length) {
    return next;
  }

  const result = {...next};
  addedSchemas.forEach((id) => delete result[id]);
  return result;
}
