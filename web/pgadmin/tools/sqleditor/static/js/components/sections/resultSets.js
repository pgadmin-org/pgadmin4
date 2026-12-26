/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import _ from 'lodash';
import gettext from 'sources/gettext';

// Treat indices as opaque. The server retains the newest row sets and
// includes commands and unavailable older results in the manifest.
export function getManifest(data, enabled) {
  if (!enabled || data.execution_id == null || !data.result_sets?.length) return null;
  const sets = [...data.result_sets].sort((a,b)=>a.index - b.index);
  const rows = sets.filter(item => item.kind === 'rows');
  if (!rows.length && sets.length === 1) return null;
  const selectable = sets.filter(item => item.kind === 'command' || item.available !== false);
  const selected = selectable.find(item => item.index === data.active_result_index) ?? selectable.at(-1);
  return {
    id: data.execution_id, sets,
    // Keep the mounted row window independent from the command being viewed.
    active: selected?.kind === 'rows' ? selected.index : undefined,
    command: selected?.kind === 'command' ? selected : null,
    truncated: Boolean(data.result_sets_truncated),
    // Only a lone result set that came last is edited the way it was before
    // several could be kept.
    multiple: rows.length > 1 || rows[0] !== sets.at(-1) || Boolean(data.result_sets_truncated),
    // Set after COMMIT or ROLLBACK.
    readOnly: false,
  };
}

export function retainsResults(previous, data) {
  return Boolean(previous && previous.id === data.execution_id &&
    data.active_result_index === null && data.result_sets?.length);
}

export function resultParams(manifest) {
  if (manifest?.active == null || manifest.command) return {};
  return {execution_id: manifest.id, result_index: manifest.active};
}

export function resultUrl(url, params) {
  if (params?.result_index == null) return url;
  return url + (url.includes('?') ? '&' : '?') + new URLSearchParams(params).toString();
}

export function editPermissions(data, manifest, multipleEditable=false) {
  // One of several result sets is only editable if the server says so.
  const allowed = manifest?.multiple ?
    Boolean(multipleEditable) && data.can_edit === true && !data.rows_truncated :
    data.can_edit !== false;
  const canEdit = allowed && !manifest?.readOnly &&
    Object.keys(data.primary_keys || {}).length > 0;
  return {can_edit: canEdit, can_insert: canEdit && data.can_insert !== false};
}

export function isDirty(changes) {
  return Boolean(_.size(changes?.updated) || _.size(changes?.added) || _.size(changes?.deleted));
}

// The rows as they are once the changes were saved. row_added holds the
// refetched row for an INSERT, and for an UPDATE the row as saved, with the
// values that generated columns and triggers set (it is null when the UPDATE
// could not return it).
export function applySave(rows, changes, queryResults, clientPK) {
  if (changes.delete_all) return [];
  const saved = Object.assign({}, ...(queryResults || []).map(res=>res.row_added || {}));
  return rows.filter(row=>!(row[clientPK] in (changes.deleted || {})))
    .map(row=>row[clientPK] in saved ? {...row, ...saved[row[clientPK]]} : row);
}

// The server keeps the rows of a script as they were when it ran. This holds
// what was saved since, for when rows are fetched again.
export class SavedChanges {
  constructor() {
    this.entries = [];
    this.keyColumns = [];
    this.allDeleted = false;
  }

  static key(row, columns) {
    return JSON.stringify(columns.map(col=>_.isNil(row[col]) ? null : String(row[col])));
  }

  add(changes, savedRows, keyColumns, clientPK, from=1) {
    this.keyColumns = keyColumns;
    if (changes.delete_all) {
      this.entries = [];
      this.allDeleted = true;
      return;
    }
    const byClientPK = _.keyBy(savedRows, clientPK);
    // Look all of them up first, as rows may have swapped their keys.
    const targets = [
      ..._.map(changes.updated, (change, pk)=>[change.primary_keys, byClientPK[pk]]),
      ..._.map(changes.deleted, keys=>[keys, null]),
    ].filter(([, row])=>row !== undefined).map(([keys, row])=>{
      const key = SavedChanges.key(keys, keyColumns);
      return [key, this.entries.find(item=>item.current === key), row];
    });
    targets.forEach(([key, found, row])=>{
      let entry = found;
      if (!entry) {
        // A new row that has taken over the key of an earlier one was not
        // returned by the script.
        if (this.entries.some(item=>item.original === key)) return;
        entry = {original: key};
        this.entries.push(entry);
      }
      entry.current = row && SavedChanges.key(row, keyColumns);
      entry.row = row && (entry.from ? row : _.omit(row, clientPK));
    });
    // Inserts have no counterpart in the server snapshot. Keep the returned
    // values and client id at the start of their original page.
    const inserted = savedRows.filter(row=>Object.hasOwn(changes.added || {}, row[clientPK]));
    this.entries = inserted.map(row=>({
      from, row, current: SavedChanges.key(row, keyColumns),
    })).concat(this.entries);
  }

  apply(rows, from=1) {
    if (!this.entries.length) return this.allDeleted ? [] : rows;
    const byOriginal = new Map();
    const inserts = new Map();
    for (const entry of this.entries) {
      if (entry.original) byOriginal.set(entry.original, entry);
      else if (entry.row) {
        if (!inserts.has(entry.from)) inserts.set(entry.from, []);
        inserts.get(entry.from).push(entry.row);
      }
    }
    if (this.allDeleted || !rows.length) return inserts.get(from) || [];
    return rows.reduce((result, row, index)=>{
      const added = inserts.get(from + index);
      if (added) result.push(...added);
      const entry = byOriginal.get(SavedChanges.key(row, this.keyColumns));
      if (!entry) result.push(row);
      else if (entry.row) result.push({...row, ...entry.row});
      return result;
    }, []);
  }
}

export function affectedText(count) {
  if (count == null) return '';
  return count === 1 ? gettext('1 row affected') : gettext('%s rows affected', count);
}

export function statementStatus(item, position) {
  const rows = item.kind === 'rows';
  const count = rows ? item.row_count : item.rows_affected;
  let tag = item.command_tag || gettext('Statement');
  // PostgreSQL command tags may include a count, e.g. SELECT 12, INSERT 0 1.
  if (count != null) tag = tag.replace(/^INSERT \d+ \d+$/, 'INSERT').replace(/\s+\d+$/, '');
  let detail = affectedText(count);
  if (rows && count != null) {
    detail = count === 1 ? gettext('1 row returned') : gettext('%s rows returned', count);
  }
  const parts = [gettext('Statement %s: %s', position + 1, tag), detail || gettext('Completed')];
  if (rows && item.rows_truncated) parts.push(gettext('Row limit reached'));
  if (rows && item.available === false) parts.push(gettext('Result unavailable'));
  return parts.join(' · ');
}

export function batchSummary(sets) {
  const rows = sets.filter(item=>item.kind === 'rows').length;
  const commands = sets.length - rows;
  return [
    gettext('%s statements completed', sets.length),
    rows === 1 ? gettext('1 result set') : gettext('%s result sets', rows),
    commands === 1 ? gettext('1 command') : gettext('%s commands', commands),
  ].join(' · ');
}
