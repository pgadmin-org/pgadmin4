/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

const isSchema = (row) => row?.object_type === 'Schema';

/*
 * The 'Select All Rows' checkbox selects many rows in one go, while a click
 * on a row changes just that row. A schema row grants privileges on the schema
 * itself (for example CREATE), so selecting everything must not silently pick
 * the schemas too. Schemas can still be selected one at a time.
 *
 * The header checkbox is left half-checked once the schemas are skipped, and
 * its next click asks for 'select everything' again, so that click clears the
 * selection instead. A click on a lone schema row can't be told from it by
 * looking at the result alone, so the updater is run on an empty selection:
 * a header click picks every row, a row click picks one.
 *
 * prev: the row selection ({rowId: true}); updater: the new selection or the
 * function that makes it; rows: the table data. Returns the selection to keep.
 */
export function applyRowSelection(prev, updater, rows) {
  if (typeof updater !== 'function') {
    return updater;
  }
  const next = updater(prev);

  const probe = updater({});
  const picked = Object.keys(probe).filter((id) => probe[id]);
  if (picked.length < 2) {
    return next;
  }

  const others = picked.filter((id) => !isSchema(rows[id]));
  // Nothing but schemas to pick: select them, or the checkbox does nothing.
  if (others.length === 0) {
    return next;
  }

  // Everything but the schemas is already selected: this click clears it.
  if (others.every((id) => prev[id])) {
    return {};
  }

  const result = {};
  others.forEach((id) => { result[id] = true; });
  // A schema that was ticked by hand stays ticked.
  Object.keys(prev)
    .filter((id) => prev[id] && isSchema(rows[id]))
    .forEach((id) => { result[id] = true; });
  return result;
}
