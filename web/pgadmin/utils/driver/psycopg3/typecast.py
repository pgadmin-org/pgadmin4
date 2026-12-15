##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""
Typecast various data types so that they can be compatible with Javascript
data types.
"""
import psycopg
from psycopg.types.string import TextLoader
from psycopg.types.json import JsonDumper, _JsonDumper, _JsonLoader
from psycopg._encodings import py_codecs as encodings
from .encoding import get_encoding, configure_driver_encodings
from psycopg.types.net import InetLoader
from psycopg.types.numeric import NumericLoader, IntLoader, FloatLoader
from psycopg.adapt import Loader
from ipaddress import ip_address, ip_interface
from psycopg._encodings import py_codecs as encodings
from psycopg.pq import Format as _pq_Format

configure_driver_encodings(encodings)

# OIDs of data types which need to typecast as string to avoid JavaScript
# compatibility issues.
# e.g JavaScript does not support 64 bit integers. It has 64-bit double
# giving only 53 bits of integer range (IEEE 754)
# So to avoid loss of remaining 11 bits (64-53) we need to typecast bigint to
# string.

TO_STRING_DATATYPES = (
    # To cast bytea, interval type
    17, 1186,

    # date, timestamp, timestamp with zone, time without time zone
    1082, 1114, 1184, 1083
)

TO_STRING_NUMERIC_DATATYPES = (
    # Real, double precision, numeric, bigint
    700, 701, 1700, 20
)

# OIDs of array data types which need to typecast to array of string.
# This list may contain:
# OIDs of data types from PSYCOPG_SUPPORTED_ARRAY_DATATYPES as they need to be
# typecast to array of string.
# Also OIDs of data types which psycopg does not typecast array of that
# data type. e.g: uuid, bit, varbit, etc.

TO_ARRAY_OF_STRING_DATATYPES = (
    # To cast bytea[] type
    1001,

    # bigint[]
    1016,

    # double precision[], real[]
    1022, 1021,

    # bit[], varbit[]
    1561, 1563,
)

# OID of record array data type
RECORD_ARRAY = (2287,)

# OIDs of builtin array datatypes supported by psycopg
# OID reference psycopg/psycopg/typecast_builtins.c
#
# For these array data types psycopg returns result in list.
# For all other array data types psycopg returns result as string (string
# representing array literal)
# e.g:
#
# For below two sql psycopg returns result in different formats.
#   SELECT '{foo,bar}'::text[];
#   print('type of {} ==> {}'.format(res[0], type(res[0])))
#   SELECT '{<a>foo</a>,<b>bar</b>}'::xml[];
#   print('type of {} ==> {}'.format(res[0], type(res[0])))
#
# Output:
#   type of ['foo', 'bar'] ==> <type 'list'>
#   type of {<a>foo</a>,<b>bar</b>} ==> <type 'str'>

PSYCOPG_SUPPORTED_BUILTIN_ARRAY_DATATYPES = (
    1016, 1005, 1006, 1007, 1021, 1022, 1231,
    1002, 1003, 1009, 1014, 1015, 1014, 1015,
    1000, 1115, 1185, 1183, 1270, 1182, 1187,
    1001, 1028, 1013, 1041, 651, 1040
)

# json, jsonb
# OID reference psycopg/lib/_json.py
PSYCOPG_SUPPORTED_JSON_TYPES = (114, 3802)

# json[], jsonb[]
PSYCOPG_SUPPORTED_JSON_ARRAY_TYPES = (199, 3807)

ALL_JSON_TYPES = PSYCOPG_SUPPORTED_JSON_TYPES +\
    PSYCOPG_SUPPORTED_JSON_ARRAY_TYPES

# INET[], CIDR[]
# OID reference psycopg/lib/_ipaddress.py
PSYCOPG_SUPPORTED_IPADDRESS_ARRAY_TYPES = (1041, 651)

# uuid[], uuid
# OID reference psycopg/lib/extras.py
PSYCOPG_SUPPORTED_IPADDRESS_ARRAY_TYPES = (2951, 2950)

# int4range, int8range, numrange, daterange tsrange, tstzrange
# OID reference psycopg/lib/_range.py
PSYCOPG_SUPPORTED_RANGE_TYPES = (3904, 3926, 3906, 3912, 3908, 3910)

# int4multirange, int8multirange, nummultirange, datemultirange tsmultirange,
# tstzmultirange[]
PSYCOPG_SUPPORTED_MULTIRANGE_TYPES = (4535, 4451, 4536, 4532, 4533, 4534)

# int4range[], int8range[], numrange[], daterange[] tsrange[], tstzrange[]
# OID reference psycopg/lib/_range.py
PSYCOPG_SUPPORTED_RANGE_ARRAY_TYPES = (3905, 3927, 3907, 3913, 3909, 3911)

# int4multirange[], int8multirange[], nummultirange[],
# datemultirange[] tsmultirange[], tstzmultirange[]
PSYCOPG_SUPPORTED_MULTIRANGE_ARRAY_TYPES = (6155, 6150, 6157, 6151, 6152, 6153)


def register_global_typecasters():
    # This registers a unicode type caster for datatype 'RECORD_ARRAY'.
    psycopg.adapters.register_loader(
        2287, TextLoaderpgAdmin)

    for typ in TO_STRING_DATATYPES + TO_STRING_NUMERIC_DATATYPES +\
            PSYCOPG_SUPPORTED_RANGE_TYPES + PSYCOPG_SUPPORTED_MULTIRANGE_TYPES:
        psycopg.adapters.register_loader(typ,
                                         TextLoaderpgAdmin)

    # Define type caster to convert pg array types of above types into
    # array of string type
    for typ in TO_ARRAY_OF_STRING_DATATYPES:
        psycopg.adapters.register_loader(typ, TextLoaderpgAdmin)

    psycopg.adapters.register_loader("json",
                                     TextLoaderpgAdmin)
    psycopg.adapters.register_loader("jsonb",
                                     TextLoaderpgAdmin)

    # psycopg.types.json.set_json_loads(loads=lambda x: x)

    class JsonDumperpgAdmin(_JsonDumper):

        def dump(self, obj):
            return self.dumps(obj).encode()

    psycopg.adapters.register_dumper(dict, JsonDumperpgAdmin)


def register_string_typecasters(connection):
    # raw_unicode_escape used for SQL ASCII will escape the
    # characters. Here we unescape them using unicode_escape
    # and send ahead. When insert update is done, the characters
    # are escaped again and sent to the DB.
    for typ in (19, 18, 25, 1042, 1043, 0):
        if connection:
            connection.adapters.register_loader(typ, TextLoaderpgAdmin)


def refresh_cursor_loaders(cur):
    """
    Apply loaders registered on a cursor to the result it already holds.

    psycopg 3.3 does this itself whenever a loader is registered on a
    cursor, but 3.2 (the newest that runs on Python 3.9) keeps using the
    loaders that were in place when the query ran, so loaders registered
    to download a result would otherwise be ignored. This does what 3.3's
    BaseCursor._loaders_changed does.
    """
    if getattr(cur.adapters, '_register_loader_callback', None) or \
            not hasattr(cur, '_tx'):
        return

    cur._tx = psycopg.adapt.Transformer(cur)
    pos = cur._pos
    if cur._iresult < len(cur._results):
        cur._select_current_result(cur._iresult)
        cur._pos = pos


def register_numeric_typecasters(_cursor):
    # These original loader registration works on cursor level

    _cursor.adapters.register_loader(1700,
                                     NumericLoader)
    _cursor.adapters.register_loader(700,
                                     FloatLoader)
    _cursor.adapters.register_loader(701,
                                     FloatLoader)
    _cursor.adapters.register_loader(20,
                                     IntLoader)
    refresh_cursor_loaders(_cursor)


def register_binary_typecasters(connection, bytea_as_hex=False):
    # The new classes can be registered globally, on a connection, on a cursor
    #
    # By default bytea values are replaced by a 'binary data' placeholder so
    # that potentially large values are never sent to the client. With
    # bytea_as_hex they are returned as the text PostgreSQL sends for them
    # instead, which is the hex form (\x...) as the session sets
    # bytea_output to hex.
    if bytea_as_hex:
        connection.adapters.register_loader(17, ByteaHexLoader)
        connection.adapters.register_loader(1001, TextLoaderpgAdmin)
        connection.adapters.register_loader(17, ByteaHexBinaryLoader)
    else:
        connection.adapters.register_loader(17, ByteaLoader)
        connection.adapters.register_loader(1001, ByteaLoader)
        connection.adapters.register_loader(17, ByteaBinaryLoader)

    # Results are fetched in text format, so a binary bytea[] is never seen
    # in practice; keep the placeholder for it in both modes.
    connection.adapters.register_loader(1001, ByteaBinaryLoader)
    refresh_cursor_loaders(connection)


def register_array_to_string_typecasters(connection=None):
    type_array = PSYCOPG_SUPPORTED_BUILTIN_ARRAY_DATATYPES +\
        PSYCOPG_SUPPORTED_JSON_ARRAY_TYPES +\
        PSYCOPG_SUPPORTED_IPADDRESS_ARRAY_TYPES +\
        PSYCOPG_SUPPORTED_RANGE_ARRAY_TYPES + \
        PSYCOPG_SUPPORTED_MULTIRANGE_ARRAY_TYPES + \
        TO_ARRAY_OF_STRING_DATATYPES

    for typ in type_array:
        if connection:
            connection.adapters.register_loader(typ,
                                                TextLoaderpgAdmin)


def register_binary_data_typecasters(cur):
    # Register type caster to fetch original binary data for bytea type.
    cur.adapters.register_loader(17,
                                 ByteaDataLoader)

    cur.adapters.register_loader(1001,
                                 ByteaDataLoader)

    cur.adapters.register_loader(17,
                                 ByteaBinaryDataLoader)

    cur.adapters.register_loader(1001,
                                 ByteaBinaryDataLoader)
    refresh_cursor_loaders(cur)


class InetLoader(InetLoader):
    def load(self, data):
        if isinstance(data, memoryview):
            data = bytes(data)

        if b"/" in data:
            return str(ip_interface(data.decode()))
        else:
            return str(ip_address(data.decode()))


# The new classes can be registered globally, on a connection, on a cursor
psycopg.adapters.register_loader("inet", InetLoader)
psycopg.adapters.register_loader("cidr", InetLoader)


class ByteaLoader(Loader):
    def load(self, data):
        return 'binary data' if data is not None else None


class ByteaBinaryLoader(Loader):
    format = _pq_Format.BINARY

    def load(self, data):
        return 'binary data' if data is not None else None


def _unescape_bytea(data):
    """Convert bytea output in PostgreSQL's escape format to bytes: '\\\\'
    is a backslash, '\\nnn' an octal byte, and anything else is literal."""
    out = bytearray()
    i = 0
    while i < len(data):
        if data[i] == 0x5c:  # backslash
            if data[i + 1] == 0x5c:
                out.append(0x5c)
                i += 2
            else:
                out.append(int(data[i + 1:i + 4], 8))
                i += 4
        else:
            out.append(data[i])
            i += 1
    return bytes(out)


class ByteaHexLoader(Loader):
    # Returns bytea values as hex text (\x...). The session sets
    # bytea_output to hex, but a query may change it to escape, so that
    # format is converted.
    def load(self, data):
        if data is None:
            return None
        raw = bytes(data)
        if raw.startswith(b'\\x'):
            return raw.decode('ascii')
        return '\\x' + _unescape_bytea(raw).hex()


class ByteaHexBinaryLoader(Loader):
    format = _pq_Format.BINARY

    def load(self, data):
        if data is None:
            return None
        return '\\x' + bytes(data).hex()


class ByteaDataLoader(Loader):
    # Loads the actual binary data.
    def load(self, data):
        if data is None:
            return None
        raw = bytes(data) if isinstance(data, memoryview) else data
        if isinstance(raw, bytes) and raw.startswith(b'\\x'):
            return bytes.fromhex(raw[2:].decode())
        return raw


class ByteaBinaryDataLoader(Loader):
    format = _pq_Format.BINARY

    def load(self, data):
        return data if data is not None else None


class TextLoaderpgAdmin(TextLoader):
    def load(self, data):
        postgres_encoding, python_encoding = get_encoding(
            self.connection.info.encoding)
        if postgres_encoding not in ['SQLASCII', 'SQL_ASCII']:
            # In case of errors while decoding data, instead of raising error
            # replace errors with empty space.
            # Error - utf-8 code'c can not decode byte 0x7f:
            # invalid continuation byte
            if isinstance(data, memoryview):
                return bytes(data).decode(self._encoding, errors='replace')
            else:
                return data.decode(self._encoding, errors='replace')
        else:
            # SQL_ASCII Database
            try:
                if isinstance(data, memoryview):
                    return bytes(data).decode(python_encoding)
                return data.decode(python_encoding)
            except Exception:
                try:
                    if isinstance(data, memoryview):
                        return bytes(data).decode('UTF-8')
                    return data.decode('UTF-8')
                except Exception:
                    if isinstance(data, memoryview):
                        return bytes(data).decode('ascii',
                                                  errors='replace')
                    return data.decode('ascii', errors='replace')
