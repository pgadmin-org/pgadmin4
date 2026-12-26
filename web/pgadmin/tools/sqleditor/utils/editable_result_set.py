##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################


"""What is needed to save changes to one of the result sets of a script."""


class EditableResultSet:
    """
    Kept for each result set that can be edited, as the command object of the
    Query Tool only has the details of a single one.

    * command - a copy of the command object, for the table of this result.
    * columns_info - details of the columns, by name.
    * columns - the columns, in order.
    * client_primary_key - the name the client gives to its own row id.
    * is_only_result - whether it is the only result of the script, which is
      edited in the same way as when there is just one statement.
    * saved_keys - what became of the keys of rows since the script was run,
      as the result itself is not changed by a save. It has the current key
      of each row that was added or given another one, and None for each key
      that no row of the result has any more. It outlives this object, which
      is replaced when the result is loaded again.
    """

    def __init__(self, command, columns_info, columns, client_primary_key,
                 is_only_result, saved_keys):
        self.command = command
        self.columns_info = columns_info
        self.columns = columns
        self.client_primary_key = client_primary_key
        self.is_only_result = is_only_result
        self.saved_keys = saved_keys

    @property
    def _keys(self):
        return list(self.command.primary_keys or {})

    def _identify(self, row):
        # A value is not always of the same type as the client returns it.
        return tuple(str(row.get(key)) for key in self._keys)

    def get_rows_to_delete(self, deleted, cur=None):
        """
        Return the keys of the rows to delete, each of them once.

        Args:
            deleted: the keys of the rows the client asked to delete.
            cur: a cursor on the result, if all of its rows are to be
            deleted. The client may not have loaded all of them.
        """
        rows = {self._identify(row): row for row in deleted}
        if cur is None:
            return list(rows.values())
        if cur.get_rowcount() > 0:
            position = {col['name']: col['pos'] for col in self.columns
                        if col['name'] in self._keys}
            for values in cur.fetchwindow(
                    0, cur.get_rowcount() - 1, _tupples=True):
                row = {key: values[pos] for key, pos in position.items()}
                identity = self._identify(row)
                if identity not in self.saved_keys:
                    rows.setdefault(identity, row)
        # Inserts may have been saved even when the snapshot was empty.
        for identity, row in self.saved_keys.items():
            if row is not None:
                rows.setdefault(identity, row)
        return list(rows.values())

    def add_saved(self, changed_data, deleted, updated, added):
        """
        Take note of changes that were saved.

        Args:
            changed_data: as sent by the client.
            deleted: the keys of the rows that were deleted.
            updated: the updated rows as the server returned them, by their
            index in changed_data. Some may be missing.
            added: the added rows as the server returned them.
        """
        for row in deleted:
            self.saved_keys[self._identify(row)] = None
        for index, row in (changed_data.get('updated') or {}).items():
            # A trigger can set another key than the client did, or even if
            # the client did not change the key.
            values = {**row['primary_keys'], **row['data'],
                      **updated.get(index, {})}
            current = {key: values[key] for key in self._keys}
            old = self._identify(row['primary_keys'])
            if self._identify(current) != old:
                self.saved_keys[old] = None
                self.saved_keys[self._identify(current)] = current
        # Last, as they can have a key that another row had until now.
        for row in added:
            if all(key in row for key in self._keys):
                self.saved_keys[self._identify(row)] = {
                    key: row[key] for key in self._keys}
