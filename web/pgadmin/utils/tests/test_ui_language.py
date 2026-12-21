##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

import config
from pgadmin.utils.route import BaseTestGenerator
from pgadmin.utils.ui_language import configured_default_language, \
    language_to_store, match_browser_language

ALL = None
SIMPLIFIED_ONLY = ['en', 'zh_Hans_CN']


class MatchBrowserLanguageTestCase(BaseTestGenerator):
    scenarios = [
        ('Exact region match', dict(accepted=['fr-FR', 'fr', 'en'],
                                    languages=ALL, expected='fr')),
        ('Region key', dict(accepted=['pt-BR'], languages=ALL,
                            expected='pt_BR')),
        ('Primary subtag fallback', dict(accepted=['pt-PT', 'pt'],
                                         languages=ALL, expected='pt_BR')),
        ('Region on a plain key', dict(accepted=['de-AT'], languages=ALL,
                                       expected='de')),
        ('zh-TW', dict(accepted=['zh-TW'], languages=ALL,
                       expected='zh_Hant_TW')),
        ('zh-HK', dict(accepted=['zh-HK'], languages=ALL,
                       expected='zh_Hant_TW')),
        ('zh-MO', dict(accepted=['zh-MO'], languages=ALL,
                       expected='zh_Hant_TW')),
        ('zh-Hant', dict(accepted=['zh-Hant'], languages=ALL,
                         expected='zh_Hant_TW')),
        ('zh-Hant-HK', dict(accepted=['zh-Hant-HK'], languages=ALL,
                            expected='zh_Hant_TW')),
        ('zh-CN', dict(accepted=['zh-CN'], languages=ALL,
                       expected='zh_Hans_CN')),
        ('zh', dict(accepted=['zh'], languages=ALL, expected='zh_Hans_CN')),
        ('zh-SG', dict(accepted=['zh-SG'], languages=ALL,
                       expected='zh_Hans_CN')),
        ('Simplified script, Traditional region',
         dict(accepted=['zh-Hans-HK'], languages=ALL,
              expected='zh_Hans_CN')),
        ('zh-Hans-TW', dict(accepted=['zh-Hans-TW'], languages=ALL,
                            expected='zh_Hans_CN')),
        ('Private-use subtags are not a region',
         dict(accepted=['zh-CN-x-tw'], languages=ALL,
              expected='zh_Hans_CN')),
        ('Extension subtags are not a script',
         dict(accepted=['zh-u-hant'], languages=ALL,
              expected='zh_Hans_CN')),
        ('Region before an extension',
         dict(accepted=['zh-TW-u-ca-roc'], languages=ALL,
              expected='zh_Hant_TW')),
        ('Case and underscore', dict(accepted=['ZH_hant_tw'], languages=ALL,
                                     expected='zh_Hant_TW')),
        ('First match in browser order', dict(accepted=['xx', 'ja'],
                                              languages=ALL, expected='ja')),
        ('Unknown', dict(accepted=['xx'], languages=ALL, expected=None)),
        ('Wildcard', dict(accepted=['*'], languages=ALL, expected=None)),
        ('Nothing', dict(accepted=[], languages=ALL, expected=None)),
        ('Traditional not offered', dict(accepted=['zh-TW'],
                                         languages=SIMPLIFIED_ONLY,
                                         expected=None)),
    ]

    def setUp(self):
        pass

    def runTest(self):
        languages = self.languages if self.languages is not None \
            else list(config.LANGUAGES)
        self.assertEqual(
            match_browser_language(self.accepted, languages), self.expected)


class ConfiguredDefaultLanguageTestCase(BaseTestGenerator):
    scenarios = [
        ('Unset', dict(value=None, expected=None)),
        ('Known', dict(value='fr', expected='fr')),
        ('Browser-style code', dict(value='fr_FR', expected=None)),
        ('Language name', dict(value='French', expected=None)),
        ('Empty', dict(value='', expected=None)),
    ]

    def setUp(self):
        self._orig = getattr(config, 'DEFAULT_LANGUAGE', None)
        config.DEFAULT_LANGUAGE = self.value

    def tearDown(self):
        config.DEFAULT_LANGUAGE = self._orig

    def runTest(self):
        self.assertEqual(configured_default_language(), self.expected)


class LanguageToStoreTestCase(BaseTestGenerator):
    scenarios = [
        ('Form language, nothing stored',
         dict(form='fr', stored=None, shown='de', expected='fr')),
        ('Form language beats stored',
         dict(form='fr', stored='it', shown='de', expected='fr')),
        ('No form, nothing stored',
         dict(form=None, stored=None, shown='de', expected='de')),
        ('No form, stored kept',
         dict(form=None, stored='it', shown='de', expected=None)),
        ('Empty form value is absent',
         dict(form='', stored=None, shown='de', expected='de')),
    ]

    def setUp(self):
        pass

    def runTest(self):
        self.assertEqual(
            language_to_store(self.form, self.stored, self.shown),
            self.expected)
