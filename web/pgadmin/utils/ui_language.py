##########################################################################
#
# pgAdmin 4 - PostgreSQL Tools
#
# Copyright (C) 2013 - 2026, The pgAdmin Development Team
# This software is released under the PostgreSQL Licence
#
##########################################################################

"""Choose the UI language before the user has picked one."""

import config

# Browser subtags that mean Traditional Chinese. Werkzeug's best_match
# finds no key for these, so they are matched here.
_TRADITIONAL_CHINESE = {'hant', 'tw', 'hk', 'mo'}


def _norm(tag):
    return tag.lower().replace('_', '-')


def configured_default_language():
    """Return config.DEFAULT_LANGUAGE if pgAdmin ships it, else None."""
    language = getattr(config, 'DEFAULT_LANGUAGE', None)
    if isinstance(language, str) and language in config.LANGUAGES:
        return language
    return None


def match_browser_language(accepted, languages):
    """Return the first of the browser's languages, in its order, that
    one of languages translates, or None.
    """
    languages = list(languages)
    by_norm = {_norm(key): key for key in languages}

    for tag in accepted:
        subtags = _norm(tag).split('-')
        if subtags[0] == '*':
            continue

        key = by_norm.get('-'.join(subtags))
        if key:
            return key

        if subtags[0] == 'zh':
            # A one-letter subtag starts an extension or private use, so
            # nothing after it is a script or a region.
            head = []
            for sub in subtags[1:]:
                if len(sub) == 1:
                    break
                head.append(sub)
            traditional = 'hans' not in head and \
                _TRADITIONAL_CHINESE.intersection(head)
            key = 'zh_Hant_TW' if traditional else 'zh_Hans_CN'
            if key in languages:
                return key
            continue

        for key in languages:
            if _norm(key).split('-')[0] == subtags[0]:
                return key

    return None


def language_to_store(form_language, stored, shown):
    """Return the language to save as the user's preference at login, or
    None to leave it alone.
    """
    if form_language:
        return form_language
    if stored is None:
        return shown
    return None
