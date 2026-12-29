##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import codecs

from pgadmin.utils.route import BaseTestGenerator
from pgadmin.tools.sqleditor import charset_label


class TestDownloadCharsetLabel(BaseTestGenerator):
    """
    The download's Content-Type must name its charset with an IANA label,
    not Python's codec name, so other software can decode the file.
    """
    scenarios = [
        (encoding, dict(encoding=encoding, expected=expected))
        for encoding, expected in [
            ('utf-8', 'utf-8'),
            ('utf-8-sig', 'utf-8'),
            ('utf-16', 'utf-16'),
            ('utf-16-le', 'utf-16le'),
            ('utf-16-be', 'utf-16be'),
            ('utf-32', 'utf-32'),
            ('utf-32-le', 'utf-32le'),
            ('utf-32-be', 'utf-32be'),
            ('latin-1', 'iso-8859-1'),
            ('iso-8859-15', 'iso-8859-15'),
            ('windows-1250', 'windows-1250'),
            ('windows-1252', 'windows-1252'),
            ('windows-1258', 'windows-1258'),
            ('cp874', 'windows-874'),
            ('ascii', 'us-ascii'),
            ('koi8-r', 'koi8-r'),
            ('euc-jp', 'euc-jp'),
            ('euc-kr', 'euc-kr'),
            ('shift_jis', 'shift_jis'),
            ('cp932', 'windows-31j'),
            ('iso2022_jp', 'iso-2022-jp'),
            ('big5hkscs', 'big5-hkscs'),
            ('gb18030', 'gb18030'),
            ('cp437', 'ibm437'),
            ('cp850', 'ibm850'),
            ('cp866', 'ibm866'),
            ('mac-roman', 'macintosh'),
        ]
    ]

    def runTest(self):
        # The endpoint passes the label function the canonical name.
        canonical = codecs.lookup(self.encoding).name
        self.assertEqual(charset_label(canonical), self.expected)
