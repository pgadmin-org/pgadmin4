/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// 'sources/gettext' is mapped to fake_gettext in Jest, so load the real AMD
// module by its path and give it a catalog.
function loadGettext(catalog) {
  const originalDefine = global.define;
  let gettext;

  global.define = (_deps, factory) => {
    gettext = factory(catalog);
  };
  try {
    jest.isolateModules(() => {
      require('../../pgadmin/static/js/gettext.js');
    });
  } finally {
    global.define = originalDefine;
  }

  return gettext;
}

describe('gettext with a catalog that has a header', () => {
  const header = 'Project-Id-Version: pgAdmin 4 9.20\nLanguage: uk\n';
  let gettext;

  beforeEach(() => {
    gettext = loadGettext({
      '': header,
      'Statistics': 'Статистика',
      'Drop %s?': 'Видалити %s?',
    });
  });

  it('returns empty text as it is, not the header', () => {
    expect(gettext('')).toBe('');
  });

  it('returns empty text when there are substitutions', () => {
    expect(gettext('', 'Sarah')).toBe('');
  });

  it('returns undefined and null as they are', () => {
    expect(gettext(undefined)).toBeUndefined();
    expect(gettext(null)).toBeNull();
  });

  it('still translates other text', () => {
    expect(gettext('Statistics')).toBe('Статистика');
    expect(gettext('Drop %s?', 'table')).toBe('Видалити table?');
    expect(gettext('Not in the catalog')).toBe('Not in the catalog');
  });
});
