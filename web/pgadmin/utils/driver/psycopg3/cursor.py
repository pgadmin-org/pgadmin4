##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Implementation of an extended cursor, which returns ordered dictionary when
fetching results from it, and also takes care of the duplicate column name in
result.
"""

import asyncio
import threading
import weakref
from collections import OrderedDict
from flask import g, current_app
from psycopg import (Cursor as _cursor, AsyncCursor as _async_cursor,
                     AsyncServerCursor as _async_server_cursor,
                     DatabaseError, Error, InterfaceError)
from psycopg._preparing import Prepare
from psycopg.adapt import Transformer
from psycopg.generators import fetch, send
from psycopg.pq import ExecStatus
from psycopg.rows import dict_row, tuple_row
from psycopg._encodings import py_codecs as encodings
from .encoding import configure_driver_encodings

configure_driver_encodings(encodings)

# One lock per psycopg AsyncConnection, shared by every thread that drives it
# through AsyncDictCursor. Each call runs in its own event loop (asyncio.run),
# but psycopg guards the connection with an asyncio.Lock, which only works
# within a single loop: if two threads use the same connection at once, the
# lock binds to one thread's loop and is left with a waiter that never wakes,
# after which every execute() on that connection fails with "is bound to a
# different event loop". Serialising the calls here means the asyncio.Lock is
# never contended. See #7155.
_conn_locks = weakref.WeakKeyDictionary()
_conn_locks_guard = threading.Lock()


def _connection_lock(conn):
    with _conn_locks_guard:
        lock = _conn_locks.get(conn)
        if lock is None:
            lock = _conn_locks[conn] = threading.RLock()
        return lock


class _WrapperColumn(object):
    """
    class _WrapperColumn(object)

    A wrapper class, which wraps the individual description column object,
    to allow identify the duplicate column name, created by PostgreSQL database
    server implicitly during query execution.

    Methods:
    -------
    * __init__(_col, _name)
    - Initialize the wrapper around the description column object, which will
      present the dummy name when available instead of the duplicate name.

    * __getattribute__(name)
    - Get attributes from the original column description (which is a named
      tuple) except for few of the attributes of this object (i.e. orig_col,
      dummy_name, __class__, to_dict) are part of this object.

    * __getitem__(idx)
    - Get the item from the original object except for the 0th index item,
      which is for 'name'.

    * __setitem__(idx, value)
    * __delitem__(idx)
    - Override them to make the operations on original object.

    * to_dict()
    - Converts original objects data as OrderedDict (except the name will same
      as dummy name (if available), and one more parameter as 'display_name'.
    """

    def __init__(self, _col, _name):
        """Initializer for _WrapperColumn"""
        self.orig_col = _col
        self.dummy_name = _name

    def __getattribute__(self, name):
        """Getting the attributes from the original object. (except few)"""
        if (name == 'orig_col' or name == 'dummy_name' or
                name == '__class__' or name == 'to_dict'):
            return object.__getattribute__(self, name)
        elif name == 'name':
            res = object.__getattribute__(self, 'dummy_name')
            if res is not None:
                return res
        return self.orig_col.__getattribute__(name)

    def __getitem__(self, idx):
        """Overrides __getitem__ to fetch item from original object"""
        if idx == 0 and self.dummy_name is not None:
            return self.dummy_name
        return self.orig_col.__getitem__(idx)

    def __setitem__(self, *args, **kwargs):
        """Orverrides __setitem__ to do the operations on original object."""
        return self.orig_col.__setitem__(*args, **kwargs)

    def __delitem__(self, *args, **kwargs):
        """Orverrides __delitem__ to do the operations on original object."""
        return self.orig_col.__delitem__(*args, **kwargs)

    def to_dict(self):
        """
        Generates an OrderedDict from the fields of the original objects
        with avoiding the duplicate name.
        """

        ores = OrderedDict()
        ores['name'] = self.orig_col.name
        ores['type_code'] = self.orig_col.type_code
        ores['display_size'] = self.orig_col.display_size
        ores['internal_size'] = self.orig_col.internal_size
        ores['precision'] = self.orig_col.precision
        ores['scale'] = self.orig_col.scale
        ores['null_ok'] = self.orig_col.null_ok
        ores['table_oid'] = self.orig_col.table_oid
        ores['table_column'] = self.orig_col.table_column

        name = ores['name']
        if self.dummy_name:
            ores['name'] = self.dummy_name
        ores['display_name'] = name
        return ores


class DictCursor(_cursor):
    """
    DictCursor

    A class to generate the dictionary from the tuple, and also takes care of
    the duplicate column name in result description.

    Methods:
    -------
    * __init__()
    - Initialize the cursor object

    * _dict_tuple(tuple)
    - Generate a dictionary object from a tuple, based on the column
      description.

    * _ordered_description()
    - Generates the _WrapperColumn object from the description column, and
      identifies duplicate column name
    """

    def __init__(self, *args, **kwargs):
        self._odt_desc = None
        _cursor.__init__(self, *args, row_factory=dict_row)

    def _dict_tuple(self, tup):
        """
        Transform the tuple into a dictionary object.
        """
        if self._odt_desc is None:
            self._ordered_description()
        return dict((k[0], v) for k, v in zip(self._odt_desc, tup))

    def _ordered_description(self):
        """
        Transform the regular description to wrapper object, which handles
        duplicate column name.
        """
        self._odt_desc = _cursor.__getattribute__(self, 'description')
        pgresult = _cursor.__getattribute__(self, 'pgresult')
        desc = self._odt_desc

        if desc is None or len(desc) == 0:
            return

        res = list()
        od = dict((d[0], 0) for d in desc)
        col_count = 0
        for d in desc:
            dummy = None
            idx = od[d.name]
            if idx == 0:
                od[d.name] = 1
            else:
                name = d.name
                while name in od:
                    idx += 1
                    name = ("%s-%s" % (d.name, idx))
                    od[d.name] = idx
                dummy = name
            if pgresult:
                d.table_oid = pgresult.ftable(col_count)
                d.table_column = pgresult.ftablecol(col_count)
            res.append(_WrapperColumn(d, dummy))
        self._odt_desc = tuple(res)

    def ordered_description(self):
        """
        Use this to fetch the description
        """
        if self._odt_desc is None:
            self._ordered_description()
        return self._odt_desc

    def execute(self, query, params=None, *, prepare=None, binary=None):
        """
        Execute function

        ``prepare`` and ``binary`` are forwarded so this cursor stays
        substitutable for ``psycopg.Cursor``. ``psycopg.Connection.execute``
        passes ``prepare=...`` through to its underlying cursor; without
        accepting it here that high-level call raises ``TypeError``.
        """
        self._odt_desc = None
        if params is not None and len(params) == 0:
            params = None

        return _cursor.execute(self, query, params,
                               prepare=prepare, binary=binary)

    def fetchone(self):
        """
        Execute function
        """
        self.row_factory = tuple_row
        res = _cursor.fetchone(self)
        self.row_factory = dict_row
        return res

    def get_rowcount(self):
        return self.pgresult.ntuples

    def close_cursor(self):
        """
        Close the cursor.
        """
        _cursor.close(self)


class LimitedResult:
    """
    The first rows of a result, which AsyncDictCursor reads as if they were
    all of them.

    * total_rows - the number of rows that the statement returned.
    """

    status = ExecStatus.TUPLES_OK

    def __init__(self, pgresult, limit, total_rows, command_status):
        self.pgresult = pgresult
        self.ntuples = min(pgresult.ntuples, limit)
        self.total_rows = total_rows
        self.command_status = command_status

    def __getattr__(self, name):
        # Anything else, such as the columns, is that of the result.
        return getattr(self.pgresult, name)


def _is_truncated(res):
    return isinstance(res, LimitedResult) and res.total_rows > res.ntuples


class AsyncDictCursor(_async_cursor):

    # The event loop to use, rather than a new one for each call.
    event_loop = None

    def __init__(self, *args, **kwargs):
        self._odt_desc = None
        self._row_limit = None
        self._single_statement = False
        _async_cursor.__init__(self, *args, row_factory=dict_row)
        self.cursor = _async_cursor

    def _run(self, coro):
        """
        Run the coroutine to completion in an event loop, holding the
        connection's thread lock so no other thread uses the connection
        until it finishes.
        """
        with _connection_lock(self.connection):
            if self.event_loop is not None:
                return self.event_loop.run_until_complete(coro)
            return asyncio.run(coro)

    def _dict_tuple(self, tup):
        """
        Transform the tuple into a dictionary object.
        """
        if self._odt_desc is None:
            self._ordered_description()
        return dict((k[0], v) for k, v in zip(self._odt_desc, tup))

    def _ordered_description(self):
        """
        Transform the regular description to wrapper object, which handles
        duplicate column name.
        """
        self._odt_desc = self.cursor.__getattribute__(self, 'description')
        pgresult = self.cursor.__getattribute__(self, 'pgresult')
        desc = self._odt_desc

        if desc is None or len(desc) == 0:
            return

        res = list()
        od = dict((d[0], 0) for d in desc)
        col_count = 0
        for d in desc:
            dummy = None
            idx = od[d.name]
            if idx == 0:
                od[d.name] = 1
            else:
                name = d.name
                while name in od:
                    idx += 1
                    name = ("%s-%s" % (d.name, idx))
                    od[d.name] = idx
                dummy = name
            if pgresult:
                d.table_oid = pgresult.ftable(col_count)
                d.table_column = pgresult.ftablecol(col_count)
                col_count += 1

            res.append(_WrapperColumn(d, dummy))
        self._odt_desc = tuple(res)

    def ordered_description(self):
        """
        Use this to fetch the description
        """

        # if self._odt_desc is None:
        self._ordered_description()
        return self._odt_desc

    def execute(self, query, params=None, *, prepare=None, binary=None):
        """
        Execute function

        Mirrors ``DictCursor.execute`` so this cursor stays substitutable
        for ``psycopg.AsyncCursor`` when used via ``AsyncConnection.execute``.
        """
        try:
            return self._run(
                self._execute(query, params, prepare=prepare, binary=binary)
            )
        except RuntimeError as e:
            # Report the failure as a driver error rather than returning
            # as though the query ran, which left the caller reading the
            # previous (or no) result.
            current_app.logger.exception(e)
            raise InterfaceError(str(e)) from e

    async def _execute(self, query, params=None, *,
                       prepare=None, binary=None):
        """
        Execute function
        """
        if params is not None and len(params) == 0:
            params = None

        return await self.cursor.execute(self, query, params,
                                         prepare=prepare, binary=binary)

    def execute_limited(self, query, params, row_limit):
        """
        Run a query as execute() does, but keep only the first row_limit rows
        of each of its results. The query is not changed, so the server still
        runs it in full.
        """
        # The cursor may be used again, for a query without a limit.
        self._row_limit = row_limit
        try:
            return self.execute(query, params)
        finally:
            self._row_limit = None

    def execute_single(self, query):
        """
        Run a query as execute() does, but in a way that the server refuses
        it, without running any of it, if it has several statements.
        """
        self._single_statement = True
        try:
            return self.execute(query, prepare=False)
        finally:
            self._single_statement = False

    def _execute_send(self, query, *, force_extended=False, binary=None):
        super()._execute_send(
            query, force_extended=force_extended or self._single_statement,
            binary=binary)

    def _maybe_prepare_gen(self, pgq, *, prepare=None, binary=None):
        if self._row_limit is None:
            yield from super()._maybe_prepare_gen(
                pgq, prepare=prepare, binary=binary)
            return

        self._execute_send(pgq, binary=binary)
        received, results = yield from self._fetch_limited(self._row_limit)
        # Statements prepared by others may no longer be valid, for example
        # after a DROP.
        self._conn._prepared._should_discard(Prepare.NO, received)
        self._check_results(received)
        self._set_results(results)

    def _fetch_limited(self, limit):
        """
        Read the results of the query just sent, freeing the rows beyond the
        limit as they arrive.

        Returns:
            What the server returned for each statement, and the same with
            the results limited.
        """
        self._set_chunked_rows_mode(limit)
        yield from send(self._pgconn)
        received = []
        results = []
        first = last = None
        total_rows = 0
        while True:
            try:
                res = yield from fetch(self._pgconn)
            except DatabaseError:
                # The error that closed the connection says more than this.
                if any(r.status == ExecStatus.FATAL_ERROR for r in received):
                    break
                raise
            if not res:
                break

            if res.status == ExecStatus.TUPLES_CHUNK:
                first = first or res
                last = res
                total_rows += res.ntuples
                continue

            received.append(res)
            if res.status == ExecStatus.TUPLES_OK:
                if first is not None:
                    # It has no rows, and comes after the chunks. Either it
                    # or the last chunk has the command tag.
                    res = LimitedResult(
                        first, limit, total_rows,
                        res.command_status or last.command_status)
                elif res.ntuples > limit:
                    res = LimitedResult(
                        res, limit, res.ntuples, res.command_status)
            results.append(res)
            first = last = None
            total_rows = 0

            if res.status in (ExecStatus.COPY_IN, ExecStatus.COPY_OUT,
                              ExecStatus.COPY_BOTH):
                # libpq returns the same again for ever.
                break

        return received, results

    def _set_chunked_rows_mode(self, size):
        """
        Have libpq return the rows of the query just sent in several results
        of up to size rows. This needs libpq 17; without it, all the rows are
        read into memory, and those beyond the limit are ignored.
        """
        try:
            self._pgconn.set_chunked_rows_mode(size)
        except Error:
            pass

    def _select_current_result(self, i, format=None):
        res = self._results[i]
        if not isinstance(res, LimitedResult):
            super()._select_current_result(i, format=format)
            return

        # psycopg needs its own object to read the values.
        self._results[i] = res.pgresult
        try:
            super()._select_current_result(i, format=format)
        finally:
            self._results[i] = res
        self.pgresult = res
        self._rowcount = res.ntuples
        self._statusmessage = res.command_status

    @property
    def rows_truncated(self):
        """Whether the current result had more rows than were kept."""
        return _is_truncated(self.pgresult)

    def executemany(self, query, params=None):
        """
        Execute many function of regular cursor.
        """
        self._odt_desc = None
        return self.cursor.executemany(self, query, params)

    async def _close_cursor(self):
        """
         Close the cursor.
        """

        await self.cursor.close(self)

    def close_cursor(self):
        """
        Close the cursor.
        """
        self._run(self._close_cursor())

    def nextset(self):
        """
        Move to the next result of a script with several statements. Only the
        last one is shown from this cursor, so free the rows of those
        already passed rather than keep them for as long as the Query Tool
        tab is open. Results to be shown as well are taken out beforehand,
        by split_results().
        """
        passed = self._iresult
        more = self.cursor.nextset(self)
        if more:
            self._results[passed] = None
        return more

    def split_results(self, max_sets):
        """
        Take the results of a script with several statements out of the
        cursor, leaving it with only the last one, as if the statement that
        returned it had been run on its own.

        Args:
            max_sets: number of results with rows to keep. The most recent
            ones are kept. 0 keeps them all.

        Returns:
            A summary of each result, in order, and a dict of the results
            kept, by their index in the summary.
        """
        summary = []
        kept = {}
        for index, res in enumerate(self._results):
            has_rows = res.status == ExecStatus.TUPLES_OK and res.nfields > 0
            if has_rows:
                kept[index] = res
            summary.append({
                'index': index,
                'kind': 'rows' if has_rows else 'command',
                'command_tag': (res.command_status or b'').decode(),
                'row_count': res.ntuples if has_rows else None,
                'rows_truncated': _is_truncated(res),
                'rows_affected': None if has_rows else res.command_tuples,
                'available': False
            })

        if max_sets > 0:
            for index in list(kept)[:-max_sets]:
                del kept[index]
        for index in kept:
            summary[index]['available'] = True

        if len(self._results) > 1:
            self._results[:] = self._results[-1:]
            self._select_current_result(0)

        return summary, kept

    def fetchmany(self, size=None, _tupples=False):
        """
        Fetch many tuples as ordered dictionary list.
        """
        self._odt_desc = None
        self.row_factory = tuple_row
        res = self._run(self._fetchmany(size))
        if not _tupples and res is not None:
            res = [self._dict_tuple(t) for t in res]

        self.row_factory = dict_row
        return res

    async def _fetchmany(self, size=None):
        """
        Fetch many tuples as ordered dictionary list.
        """
        return await self.cursor.fetchmany(self, size)

    async def _fetchall(self):
        """
        Fetch all tuples as ordered dictionary list.
        """
        return await self.cursor.fetchall(self)

    def fetchall(self, _tupples=False):
        """
        Fetch all tuples as ordered dictionary list.
        """
        self._odt_desc = None
        self.row_factory = tuple_row
        res = self._run(self._fetchall())
        if not _tupples and res is not None:
            res = [self._dict_tuple(t) for t in res]

        self.row_factory = dict_row
        return res

    async def _fetchone(self):
        """
        Fetch all tuples as ordered dictionary list.
        """
        return await self.cursor.fetchone(self)

    def fetchone(self):
        """
        Execute function
        """
        self.row_factory = tuple_row
        res = self._run(self._fetchone())
        self.row_factory = dict_row
        return res

    def fetchwindow(self, from_rownum=0, to_rownum=0, _tupples=False):
        """
        Fetch many tuples as ordered dictionary list.
        """
        self._odt_desc = None
        self.row_factory = tuple_row
        with _connection_lock(self.connection):
            self._run(self._scrollcur(from_rownum, "absolute"))
            res = self._run(self._fetchmany(to_rownum - from_rownum + 1))
        if not _tupples and res is not None:
            res = [self._dict_tuple(t) for t in res]

        self.row_factory = dict_row
        return res

    async def _scrollcur(self, position, mode):
        """
        Fetch all tuples as ordered dictionary list.
        """
        return await self.cursor.scroll(self, position, mode=mode)

    def scroll(self, position, mode="absolute"):
        """
        Fetch all tuples as ordered dictionary list.
        """
        return self._run(self._scrollcur(position, mode))

    def get_rowcount(self):
        if self.pgresult:
            return self.pgresult.ntuples
        else:
            return -1


class RetainedResultCursor(AsyncDictCursor):
    """
    Reads a result taken out of the cursor that ran it by
    AsyncDictCursor.split_results().

    Create one for each request: it has its own position and type casters, so
    a page can be read while the same result is being downloaded.
    """

    def __init__(self, connection, pgresult):
        super().__init__(connection)
        self._tx = Transformer(self)
        self._results = [pgresult]
        self._select_current_result(0)

    def _run(self, coro):
        """
        Run the coroutine without an event loop or the connection's lock. All
        the rows are in memory, so it never has to wait for the server.
        """
        try:
            coro.send(None)
        except StopIteration as e:
            return e.value
        coro.close()
        raise InterfaceError('A retained result cannot run queries.')

    def fetchwindow(self, from_rownum=0, to_rownum=0, _tupples=False):
        """
        Fetch the rows from from_rownum to to_rownum, counted from 0. Rows
        beyond the end are left out.
        """
        if not 0 <= from_rownum <= to_rownum or \
                from_rownum >= self.get_rowcount():
            return []
        self.scroll(from_rownum)
        return self.fetchmany(to_rownum - from_rownum + 1, _tupples)


class AsyncDictServerCursor(AsyncDictCursor, _async_server_cursor):

    def __init__(self, *args, name=None, **kwargs):
        self._odt_desc = None
        kwargs['row_factory'] = dict_row
        _async_server_cursor.__init__(self, name=name, *args, **kwargs)
        self.cursor = _async_server_cursor

    async def _execute(self, query, params=None, *,
                       prepare=None, binary=None):
        """
        Execute function

        Unlike ``AsyncDictCursor``, this does not forward ``prepare`` to
        the underlying cursor: ``psycopg``'s ``AsyncServerCursor.execute``
        never accepts it (a server-side ``DECLARE CURSOR`` can't be a
        prepared statement) and raises ``TypeError`` on any unexpected
        keyword, even one whose value is ``None``.
        """
        if params is not None and len(params) == 0:
            params = None

        return await self.cursor.execute(self, query, params, binary=binary)

    def get_rowcount(self):
        return 1
