# -*- coding: utf-8 -*-
##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################
import codecs
from unittest.mock import patch
from urllib.parse import quote as url_quote
from xml.etree import ElementTree

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.browser.server_groups.servers.databases.tests import utils as \
    database_utils
from regression.python_test_utils import test_utils
import json
from pgadmin.utils import server_utils
import secrets
import config
from pgadmin.tools.sqleditor.tests.execute_query_test_utils \
    import async_poll
from pgadmin.utils.driver.psycopg3.cursor import AsyncDictCursor

# Enough rows to need three fetched batches at the 2000-row batch size, the
# last one partial. Every fetch runs in a fresh event loop (on Windows, one
# that opens a loopback socket pair), so saving this many rows must take a
# handful of fetches, not hundreds: three batches plus the empty fetch that
# ends the stream. With ten-row batches, downloads of a couple of hundred
# thousand rows stalled part-way through on Windows (#9915).
MULTI_BATCH_ROWS = 4001
MULTI_BATCH_FETCHES = 4
MULTI_BATCH_SQL = (
    'SELECT g as "A", g * 2 as "B", \'x\' as "C" '
    'FROM generate_series(1, {0}) g'.format(MULTI_BATCH_ROWS)
)


class TestDownloadCSV(BaseTestGenerator):
    """
    This class validates download csv
    """
    scenarios = [
        (
            'Download csv URL with valid query',
            dict(
                sql='SELECT 1 as "A",2 as "B",3 as "C",2300::numeric'
                    ' as "Price"',
                init_url='/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}',
                donwload_url="/sqleditor/query_tool/download/{0}",
                output_columns='"A","B","C","Price"',
                output_values='1,2,3,2300',
                is_valid_tx=True,
                is_valid=True,
                download_as_txt=False,
                filename='test.csv',
                query_commited=True
            )
        ),
        (
            'Download csv URL with wrong TX id',
            dict(
                sql='SELECT 1 as "A",2 as "B",3 as "C"',
                init_url='/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}',
                donwload_url="/sqleditor/query_tool/download/{0}",
                output_columns=None,
                output_values=None,
                is_valid_tx=False,
                is_valid=False,
                download_as_txt=False,
                filename='test.csv',
                query_commited=False
            )
        ),
        (
            'Download csv URL with wrong query',
            dict(
                sql='SELECT * FROM this_table_does_not_exist',
                init_url='/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}',
                donwload_url="/sqleditor/query_tool/download/{0}",
                output_columns=None,
                output_values=None,
                is_valid_tx=True,
                is_valid=False,
                download_as_txt=False,
                filename='test.csv',
                query_commited=False
            )
        ),
        (
            'Download as txt without filename parameter',
            dict(
                sql='SELECT 1 as "A",2 as "B",3 as "C"',
                init_url='/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}',
                donwload_url="/sqleditor/query_tool/download/{0}",
                output_columns='"A";"B";"C"',
                output_values='1;2;3',
                is_valid_tx=True,
                is_valid=True,
                download_as_txt=True,
                filename=None,
                query_commited=False
            )
        ),
        (
            'Download as csv without filename parameter',
            dict(
                sql='SELECT 1 as "A",2 as "B",3 as "C"',
                init_url='/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}',
                donwload_url="/sqleditor/query_tool/download/{0}",
                output_columns='"A","B","C"',
                output_values='1,2,3',
                is_valid_tx=True,
                is_valid=True,
                download_as_txt=False,
                filename=None,
                query_commited=False
            )
        ),
    ]

    def setUp(self):
        self._db_name = 'download_results_' + str(
            secrets.choice(range(10000, 65535)))
        self._sid = self.server_information['server_id']

        server_con = server_utils.connect_server(self, self._sid)

        self._did = test_utils.create_database(
            self.server, self._db_name
        )

    # This method is responsible for initiating query hit at least once,
    # so that download csv works
    def initiate_sql_query_tool(self, trans_id, sql_query):

        # This code is to ensure to create a async cursor so that downloading
        # csv can work.
        # Start query tool transaction
        url = '/sqleditor/query_tool/start/{0}'.format(trans_id)
        response = self.tester.post(url, data=json.dumps({"sql": sql_query}),
                                    content_type='html/json')
        self.assertEqual(response.status_code, 200)

        return async_poll(tester=self.tester,
                          poll_url='/sqleditor/poll/{0}'.format(trans_id))

    def runTest(self):

        db_con = database_utils.connect_database(self,
                                                 test_utils.SERVER_GROUP,
                                                 self._sid,
                                                 self._did)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to the database.")

        # Initialize query tool
        self.trans_id = str(secrets.choice(range(1, 9999999)))
        url = self.init_url.format(
            self.trans_id, test_utils.SERVER_GROUP, self._sid, self._did)
        response = self.tester.post(url, data=json.dumps({
            "dbname": self._db_name
        }))
        self.assertEqual(response.status_code, 200)

        res = self.initiate_sql_query_tool(self.trans_id, self.sql)

        # If invalid tx test then make the Tx id invalid so that tests fails
        if not self.is_valid_tx:
            self.trans_id = self.trans_id + '007'

        # Check character
        url = self.donwload_url.format(self.trans_id)
        # Disable the console logging from Flask logger
        self.app.logger.disabled = True
        if not self.is_valid and self.is_valid_tx:
            # The poll succeeds, but reports that the query failed
            self.assertEqual(res.status_code, 200)
            self.assertEqual(
                json.loads(res.data.decode('utf-8'))['success'], 0)
        elif self.filename is None:
            if self.download_as_txt:
                with patch('pgadmin.tools.sqleditor.blueprint.'
                           'csv_field_separator.get', return_value=';'), patch(
                        'time.time', return_value=1587031962.3808076):
                    response = self.tester.post(url, data={"query": self.sql})
                    headers = dict(response.headers)
                    # when valid query
                    self.assertEqual(response.status_code, 200)
                    csv_data = response.data.decode()
                    self.assertTrue(self.output_columns in csv_data)
                    self.assertTrue(self.output_values in csv_data)
                    self.assertEqual(headers['Content-Type'],
                                     'text/plain; charset=utf-8')
                    self.assertIn('1587031962.txt',
                                  headers['Content-Disposition'])
            else:
                with patch('time.time', return_value=1587031962.3808076):
                    response = self.tester.post(url, data={"query": self.sql})
                    headers = dict(response.headers)
                    # when valid query
                    self.assertEqual(response.status_code, 200)
                    csv_data = response.data.decode()
                    self.assertTrue(self.output_columns in csv_data)
                    self.assertTrue(self.output_values in csv_data)
                    self.assertIn('text/csv', headers['Content-Type'])
                    self.assertIn('1587031962.csv',
                                  headers['Content-Disposition'])

        else:
            data = {
                "query": self.sql,
                "filename": self.filename,
                "query_commited": self.query_commited
            }
            response = self.tester.post(
                url,
                data=data
            )
            headers = dict(response.headers)
            # Enable the console logging from Flask logger
            self.app.logger.disabled = False
            if self.is_valid:
                # when valid query
                self.assertEqual(response.status_code, 200)
                csv_data = response.data.decode()
                self.assertIn(self.output_columns, csv_data)
                self.assertIn(self.output_values, csv_data)
                self.assertIn('text/csv', headers['Content-Type'])
                self.assertIn(self.filename, headers['Content-Disposition'])
            elif not self.is_valid and self.is_valid_tx:
                # When user enters wrong query
                self.assertEqual(response.status_code, 200)
                response_data = json.loads(response.data.decode('utf-8'))
                self.assertFalse(response_data['data']['status'])
                self.assertIn(
                    'relation "this_table_does_not_exist" does not exist',
                    response_data['data']['result']
                )
            else:
                # when TX id is invalid
                self.assertEqual(response.status_code, 500)

        # Close query tool
        url = '/sqleditor/close/{0}'.format(self.trans_id)
        response = self.tester.delete(url)
        self.assertEqual(response.status_code, 200)

        database_utils.disconnect_database(self, self._sid, self._did)

    def tearDown(self):
        main_conn = test_utils.get_db_connection(
            self.server['db'],
            self.server['username'],
            self.server['db_password'],
            self.server['host'],
            self.server['port'],
            self.server['sslmode']
        )
        test_utils.drop_database(main_conn, self._db_name)


# A control character that XML 1.0 does not allow at all (not even as a
# character reference), a bytea value, the two non-finite floats that JSON
# has no syntax for, and a NULL.
AWKWARD_SQL = (
    'SELECT E\'ctl\\x01char\' as "Ctl", '
    '\'\\x48656c6c6f\'::bytea as "Bytes", '
    '\'NaN\'::float8 as "NotANumber", '
    '\'Infinity\'::float8 as "Inf", '
    '\'-Infinity\'::float8 as "NegInf", '
    'NULL::text as "Nothing"'
)


class TestDownloadResultFormats(BaseTestGenerator):
    """
    Validates downloading query results as JSON and XML, the UTF BOM option
    and the output file encoding option.
    """
    SQL = 'SELECT 1 as "A", 2 as "B", \'x\' as "C"'
    INIT_URL = '/sqleditor/initialize/sqleditor/{0}/{1}/{2}/{3}'
    DOWNLOAD_URL = '/sqleditor/query_tool/download/{0}'

    scenarios = [
        (
            'Download results as JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json')
        ),
        (
            'Download results as XML',
            dict(data_format='xml', add_bom=False, encoding='utf-8',
                 expected_content_type='application/xml',
                 expected_extension='.xml')
        ),
        (
            'Download CSV with a UTF BOM',
            dict(data_format='csv', add_bom=True, encoding='utf-8',
                 expected_content_type='text/csv',
                 expected_extension='.csv')
        ),
        (
            # '€' (Euro sign) cannot be represented in Latin-1. The
            # exporter's errors='replace' contract must survive the whole
            # request/response round trip: an ASCII-only fixture would let a
            # regression that silently drops or mis-encodes the character
            # pass unnoticed.
            'Download CSV with a non-UTF output encoding',
            dict(data_format='csv', add_bom=True, encoding='latin-1',
                 expected_content_type='text/csv',
                 expected_charset='iso-8859-1',
                 expected_extension='.csv',
                 sql='SELECT 1 as "A", 2 as "B", \'€\' as "C"',
                 non_latin1_char='€')
        ),
        (
            # The issue's own case: Python calls this codec cp1252, which is
            # not a registered charset name.
            'Download CSV as windows-1252',
            dict(data_format='csv', add_bom=False, encoding='windows-1252',
                 expected_content_type='text/csv',
                 expected_charset='windows-1252',
                 expected_extension='.csv')
        ),
        (
            # utf-16 (without endianness) self-emits a BOM, so the result
            # must contain exactly one BOM, not two (a hand-prepended one
            # plus the codec's own).
            'Download CSV as utf-16 has exactly one BOM',
            dict(data_format='csv', add_bom=True, encoding='utf-16',
                 expected_content_type='text/csv', expected_charset='utf-16',
                 expected_extension='.csv')
        ),
        (
            # The exporter fetches rows a batch at a time, and the codecs that
            # self-emit a BOM do so on every encode() call, so anything
            # spanning more than one chunk is where a BOM per chunk would
            # show up. A single row cannot catch that.
            'Download multi-chunk CSV as utf-16 has exactly one BOM',
            dict(data_format='csv', add_bom=True, encoding='utf-16',
                 expected_content_type='text/csv', expected_charset='utf-16',
                 expected_extension='.csv', expected_rows=MULTI_BATCH_ROWS,
                 max_fetches=MULTI_BATCH_FETCHES,
                 sql=MULTI_BATCH_SQL)
        ),
        (
            # utf-8-sig self-emits a BOM too, so asking for one as well
            # must still produce exactly one.
            'Download CSV as utf-8-sig has exactly one BOM',
            dict(data_format='csv', add_bom=True, encoding='utf-8-sig',
                 expected_content_type='text/csv',
                 expected_extension='.csv')
        ),
        (
            # The explicit-endian codecs do not self-emit a BOM, so this is
            # the path where the exporter writes one itself, in the
            # codec's own byte order.
            'Download CSV as utf-16-le has exactly one BOM',
            dict(data_format='csv', add_bom=True, encoding='utf-16-le',
                 expected_content_type='text/csv',
                 expected_charset='utf-16le',
                 expected_extension='.csv')
        ),
        (
            # The encoding is free text, and codecs.lookup() accepts aliases
            # and stray whitespace, so the BOM decision must be made on the
            # codec's real name: 'u8' is utf-8 and still gets its BOM...
            'Download CSV with an aliased utf-8 encoding has a BOM',
            dict(data_format='csv', add_bom=True, encoding='u8',
                 expected_content_type='text/csv',
                 expected_extension='.csv')
        ),
        (
            # ...and 'utf-16 ' is utf-16, which self-emits its BOM, so it
            # must not be given a second one.
            'Download CSV as utf-16 with trailing space has one BOM',
            dict(data_format='csv', add_bom=True, encoding='utf-16 ',
                 expected_content_type='text/csv', expected_charset='utf-16',
                 expected_extension='.csv')
        ),
        (
            # JSON and XML are streamed a fetched batch at a time, so a
            # result spanning several batches must still join up into one
            # well-formed document holding every row.
            'Download multi-chunk results as JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json', expected_rows=MULTI_BATCH_ROWS,
                 sql=MULTI_BATCH_SQL)
        ),
        (
            'Download multi-chunk results as XML',
            dict(data_format='xml', add_bom=False, encoding='utf-8',
                 expected_content_type='application/xml',
                 expected_extension='.xml', expected_rows=MULTI_BATCH_ROWS,
                 sql=MULTI_BATCH_SQL)
        ),
        (
            # A bogus, non-existent codec must be rejected up front with a
            # clean 400, rather than blowing up mid-stream after a 200.
            'Download CSV with an invalid output encoding returns 400',
            dict(data_format='csv', add_bom=False, encoding='not-a-codec',
                 expected_status=400, expected_content_type=None,
                 expected_extension='.csv')
        ),
        (
            # RFC 6266 requires the quoted form once the name contains a
            # space, or the client sees a truncated filename.
            'Download with a filename containing spaces',
            dict(data_format='csv', add_bom=False, encoding='utf-8',
                 expected_content_type='text/csv',
                 expected_extension='.csv',
                 filename_override='my query results.csv')
        ),
        (
            # A name werkzeug cannot put in a latin-1 header still has to
            # reach the client, via the RFC 5987 filename* form, rather than
            # being thrown away.
            'Download with a filename outside latin-1',
            dict(data_format='csv', add_bom=False, encoding='utf-8',
                 expected_content_type='text/csv',
                 expected_extension='.csv',
                 filename_override='ohms-\u03a9.csv')
        ),
        (
            # Data that the naive serialisers get wrong: a control character
            # that XML 1.0 forbids outright, a bytea column, the non-finite
            # floats that are not valid JSON, and a NULL.
            'Download awkward data as JSON stays valid JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json', sql=AWKWARD_SQL,
                 awkward_data=True)
        ),
        (
            'Download awkward data as XML stays well formed',
            dict(data_format='xml', add_bom=False, encoding='utf-8',
                 expected_content_type='application/xml',
                 expected_extension='.xml', sql=AWKWARD_SQL,
                 awkward_data=True)
        ),
        (
            # A genuine single-row, single-column result must be written as
            # the bare value, not wrapped in the usual array/row structure,
            # per #3205.
            'Download a single-value result as JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json',
                 sql='SELECT 42 as "Value"', single_value=True)
        ),
        (
            'Download a single-value result as XML',
            dict(data_format='xml', add_bom=False, encoding='utf-8',
                 expected_content_type='application/xml',
                 expected_extension='.xml',
                 sql='SELECT 42 as "Value"', single_value=True)
        ),
        (
            # A single json, jsonb or xml value is already a document in
            # the requested format, so it is written as it is rather than
            # being quoted as a string or escaped as text.
            'Download a single json value as JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json',
                 sql='SELECT \'{"a": [1, 2]}\'::json as "Value"',
                 single_value=True, single_value_expected={'a': [1, 2]})
        ),
        (
            'Download a single jsonb value as JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json',
                 sql='SELECT \'{"a": [1, 2]}\'::jsonb as "Value"',
                 single_value=True, single_value_expected={'a': [1, 2]})
        ),
        (
            'Download a single xml value as XML',
            dict(data_format='xml', add_bom=False, encoding='utf-8',
                 expected_content_type='application/xml',
                 expected_extension='.xml',
                 sql='SELECT \'<item id="1">x</item>\'::xml as "Value"',
                 single_value=True, single_xml_document=True)
        ),
        (
            # A single-row, single-column NULL is still the direct-value
            # shape, i.e. a bare JSON null / an empty element with
            # null="true", not a row containing one null column.
            'Download a single-value NULL result as JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json',
                 sql='SELECT NULL::text as "Value"', single_value=True,
                 single_value_is_null=True)
        ),
        (
            'Download a single-value NULL result as XML',
            dict(data_format='xml', add_bom=False, encoding='utf-8',
                 expected_content_type='application/xml',
                 expected_extension='.xml',
                 sql='SELECT NULL::text as "Value"', single_value=True,
                 single_value_is_null=True)
        ),
        (
            # Zero rows must still come back as a (empty) document of the
            # requested format, not the CSV-era plain-text message under an
            # application/json or application/xml content type.
            'Download an empty result as JSON stays valid JSON',
            dict(data_format='json', add_bom=False, encoding='utf-8',
                 expected_content_type='application/json',
                 expected_extension='.json',
                 sql='SELECT 1 as "A" WHERE false', empty_result=True)
        ),
        (
            'Download an empty result as XML stays well formed',
            dict(data_format='xml', add_bom=False, encoding='utf-8',
                 expected_content_type='application/xml',
                 expected_extension='.xml',
                 sql='SELECT 1 as "A" WHERE false', empty_result=True)
        ),
    ]

    # Set per scenario; the scenarios above override these as needed.
    sql = None
    awkward_data = False
    single_value = False
    single_value_is_null = False
    single_value_expected = 42
    single_xml_document = False
    empty_result = False
    filename_override = None
    expected_charset = 'utf-8'
    non_latin1_char = None
    expected_rows = None
    max_fetches = None

    def setUp(self):
        self._db_name = 'download_results_fmt_' + str(
            secrets.choice(range(10000, 65535)))
        self._sid = self.server_information['server_id']
        server_utils.connect_server(self, self._sid)
        self._did = test_utils.create_database(self.server, self._db_name)

    def initiate_sql_query_tool(self, trans_id, sql_query):
        url = '/sqleditor/query_tool/start/{0}'.format(trans_id)
        response = self.tester.post(url, data=json.dumps({"sql": sql_query}),
                                    content_type='html/json')
        self.assertEqual(response.status_code, 200)
        return async_poll(tester=self.tester,
                          poll_url='/sqleditor/poll/{0}'.format(trans_id))

    def _assert_awkward_data(self, body):
        """The output must be parseable, whatever the data contained.

        A strict parser is the point here: XML 1.0 forbids most control
        characters outright, and NaN/Infinity are not JSON tokens, so an
        exporter that passes them straight through produces a file the
        user's next tool refuses to open.
        """
        if self.data_format == 'json':
            def reject_constant(constant):
                # json.loads accepts NaN and Infinity by default even though
                # they are not JSON; most other parsers do not, so treat them
                # as the failure they are.
                raise AssertionError(
                    '{0} is not a JSON token'.format(constant))

            parsed = json.loads(body, parse_constant=reject_constant)
            self.assertEqual(len(parsed), 1)
            row = parsed[0]
            # A NULL must survive as JSON null rather than a string.
            self.assertIsNone(row['Nothing'])
            # NaN and Infinity have to arrive as something a parser will
            # accept, i.e. not as bare NaN/Infinity tokens.
            self.assertEqual(row['NotANumber'], 'NaN')
            self.assertEqual(row['Inf'], 'Infinity')
            self.assertEqual(row['NegInf'], '-Infinity')
            # bytea is deliberately reported as a placeholder rather than its
            # contents, as it is in the grid and in CSV output, but it must
            # never leak a Python repr such as '<memory at 0x...>'.
            self.assertNotIn('memory at', str(row['Bytes']))
            return

        root = ElementTree.fromstring(body)
        self.assertEqual(root.tag, 'data_output')
        columns = {c.get('name'): c for c in root.find('row')}
        self.assertEqual(columns['Nothing'].get('null'), 'true')
        self.assertNotIn('memory at', columns['Bytes'].text or '')
        # The control character must not have been passed through verbatim.
        self.assertNotIn('\x01', body)

    def _assert_single_value(self, body):
        """A genuine single-row, single-column result must be the bare
        value, per #3205, not a one-element array / one-row document.
        """
        if self.data_format == 'json':
            parsed = json.loads(body)
            if self.single_value_is_null:
                self.assertIsNone(parsed)
            else:
                self.assertEqual(parsed, self.single_value_expected)
            return

        root = ElementTree.fromstring(body)
        if self.single_xml_document:
            # The xml value is the whole document, with no wrapper.
            self.assertEqual(root.tag, 'item')
            self.assertEqual(root.get('id'), '1')
            self.assertEqual(root.text, 'x')
            return

        self.assertEqual(root.tag, 'data_output')
        # No row/column wrapper, and no column name anywhere in sight.
        self.assertIsNone(root.find('row'))
        self.assertIsNone(root.find('column'))
        if self.single_value_is_null:
            self.assertEqual(root.get('null'), 'true')
        else:
            self.assertEqual(root.text, '42')

    def _assert_empty_result(self, body):
        """Zero rows must still come back as an (empty) document of the
        requested format, not the CSV-era plain-text message.
        """
        if self.data_format == 'json':
            self.assertEqual(json.loads(body), [])
            return

        root = ElementTree.fromstring(body)
        self.assertEqual(root.tag, 'data_output')
        self.assertEqual(list(root), [])

    def runTest(self):
        db_con = database_utils.connect_database(self,
                                                 test_utils.SERVER_GROUP,
                                                 self._sid,
                                                 self._did)
        if not db_con["info"] == "Database connected.":
            raise Exception("Could not connect to the database.")

        self.trans_id = str(secrets.choice(range(1, 9999999)))
        url = self.INIT_URL.format(
            self.trans_id, test_utils.SERVER_GROUP, self._sid, self._did)
        response = self.tester.post(url, data=json.dumps({
            "dbname": self._db_name
        }))
        self.assertEqual(response.status_code, 200)

        sql = self.sql or self.SQL
        self.initiate_sql_query_tool(self.trans_id, sql)

        url = self.DOWNLOAD_URL.format(self.trans_id)
        self.app.logger.disabled = True
        filename = self.filename_override or \
            'test{0}'.format(self.expected_extension)
        fetches = []
        real_fetchmany = AsyncDictCursor.fetchmany

        def counting_fetchmany(cur, *args, **kwargs):
            fetches.append(1)
            return real_fetchmany(cur, *args, **kwargs)

        bom_patch = patch('pgadmin.tools.sqleditor.blueprint.'
                          'csv_add_bom.get', return_value=self.add_bom)
        encoding_patch = patch('pgadmin.tools.sqleditor.blueprint.'
                               'csv_output_encoding.get',
                               return_value=self.encoding)
        fetch_patch = patch.object(AsyncDictCursor, 'fetchmany',
                                   counting_fetchmany)
        try:
            with bom_patch, encoding_patch, fetch_patch:
                response = self.tester.post(url, data={
                    "query": sql,
                    "filename": filename,
                    "format": self.data_format,
                    "query_commited": True,
                })
                # The body is streamed, so the rows are only fetched as it
                # is read; read it whilst the fetches are still being
                # counted.
                raw = response.data
        finally:
            self.app.logger.disabled = False

        headers = dict(response.headers)

        # An invalid encoding must be rejected up front with a clean error
        # status, before the streaming Response is constructed.
        expected_status = getattr(self, 'expected_status', 200)
        if expected_status != 200:
            self.assertEqual(response.status_code, expected_status)
            url = '/sqleditor/close/{0}'.format(self.trans_id)
            response = self.tester.delete(url)
            self.assertEqual(response.status_code, 200)
            database_utils.disconnect_database(self, self._sid, self._did)
            return

        self.assertEqual(response.status_code, 200)
        # Exact match: Werkzeug appends a second charset to a text/* mimetype.
        self.assertEqual(headers['Content-Type'], '{0}; charset={1}'.format(
            self.expected_content_type, self.expected_charset))
        canonical = codecs.lookup(self.encoding).name
        disposition = headers['Content-Disposition']
        try:
            filename.encode('latin-1', 'strict')
        except UnicodeEncodeError:
            # The stand-in must follow the format, and the real name must
            # still be there in percent-encoded form.
            self.assertIn('filename="download{0}"'.format(
                self.expected_extension), disposition)
            self.assertIn("filename*=UTF-8''", disposition)
            self.assertIn(url_quote(filename, safe=''), disposition)
        else:
            self.assertIn('filename="{0}"'.format(filename), disposition)

        if self.add_bom and canonical.startswith('utf'):
            # The output must carry exactly one BOM for the encoding, never
            # two (which happened when a BOM was hand-prepended for codecs
            # that already self-emit one, e.g. utf-16/utf-32).
            bom = {
                'utf-8': codecs.BOM_UTF8,
                'utf-8-sig': codecs.BOM_UTF8,
                'utf-16': codecs.BOM_UTF16,
                'utf-16-le': codecs.BOM_UTF16_LE,
                'utf-16-be': codecs.BOM_UTF16_BE,
                'utf-32': codecs.BOM_UTF32,
                'utf-32-le': codecs.BOM_UTF32_LE,
                'utf-32-be': codecs.BOM_UTF32_BE,
            }[canonical]
            self.assertTrue(raw.startswith(bom))
            # No second, redundant BOM immediately after the first.
            self.assertFalse(raw[len(bom):].startswith(bom))
            # And none further in either: the exporter encodes in chunks,
            # and a codec that emits its own BOM emits one per encode()
            # call, so a payload spanning several chunks is where a stray
            # BOM would otherwise appear. The fixture data is ASCII, so the
            # BOM byte sequence cannot occur in the encoded rows.
            self.assertEqual(raw.count(bom), 1)
        else:
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'))

        body = raw.decode(self.encoding)

        if self.awkward_data:
            self._assert_awkward_data(body)
        elif self.single_value:
            self._assert_single_value(body)
        elif self.empty_result:
            self._assert_empty_result(body)
        elif self.data_format == 'json':
            parsed = json.loads(body)
            self.assertIsInstance(parsed, list)
            self.assertEqual(parsed[0]['A'], 1)
            self.assertEqual(parsed[0]['B'], 2)
            self.assertEqual(parsed[0]['C'], 'x')
            if self.expected_rows is not None:
                self.assertEqual(len(parsed), self.expected_rows)
        elif self.data_format == 'xml':
            self.assertIn('<data_output>', body)
            self.assertIn('<column name="A">1</column>', body)
            self.assertIn('<column name="C">x</column>', body)
            self.assertIn('</data_output>', body)
            if self.expected_rows is not None:
                root = ElementTree.fromstring(body)
                self.assertEqual(len(root.findall('row')),
                                 self.expected_rows)
        else:
            self.assertIn('"A","B","C"', body)
            if self.non_latin1_char:
                # errors='replace' must turn the character Latin-1 cannot
                # encode into the codec's standard replacement rather than
                # silently dropping it or corrupting the row.
                self.assertNotIn(self.non_latin1_char, body)
                self.assertIn('?', body)
            if self.expected_rows is not None:
                # The header line plus one line per row.
                self.assertEqual(len(body.splitlines()),
                                 self.expected_rows + 1)

        if self.max_fetches is not None:
            # At least one fetch, so a patch that never saw the export
            # cannot pass for one that took very few.
            self.assertGreater(len(fetches), 0)
            self.assertLessEqual(len(fetches), self.max_fetches)

    def tearDown(self):
        # Closing the transaction and disconnecting belong here rather than
        # at the end of runTest: a failed assertion would otherwise skip
        # them and leave the connection open against a database that is
        # about to be dropped.
        url = '/sqleditor/close/{0}'.format(self.trans_id)
        self.tester.delete(url)
        database_utils.disconnect_database(self, self._sid, self._did)

        main_conn = test_utils.get_db_connection(
            self.server['db'],
            self.server['username'],
            self.server['db_password'],
            self.server['host'],
            self.server['port'],
            self.server['sslmode']
        )
        test_utils.drop_database(main_conn, self._db_name)
