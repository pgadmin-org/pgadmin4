/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// Columns sized by their data must be wide enough for the widest value as
// the grid renders it, letter spacing included (#10921).

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', () => {
  const React = require('react');
  return {
    QueryToolContext: React.createContext(null),
    QueryToolConnectionContext: React.createContext(null),
    QueryToolEventsContext: React.createContext(null),
  };
});

// The cell editors pull in ESM-only dependencies that Jest cannot load.
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolDataGrid/Editors', () => ({}));

import {
  getColumnWidth, getTextMeasurer,
} from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolDataGrid';

// A proportional font: 'W' is wide, 'i' is narrow, everything else 6.25px.
const canvasContext = {
  measureText: (text) => ({
    width: [...text].reduce((w, c) => w + ({W: 11, i: 3}[c] ?? 6.25), 0),
  }),
};

const column = {key: 'c', display_name: 'c', display_type: 't'};
// Header: 1 character plus 15 + 12 + 4 for the icon, padding and margin.
const HEADER_WIDTH = 7 + 31;

describe('QueryToolDataGrid column width', () => {
  it.each([
    ['no letter spacing', 0, 'abcd', 25],
    ['letter spacing added per character', 0.15, 'abcd', 26],
    ['letter spacing outside the BMP', 0.5, '\u{1F600}\u{1F600}', 14],
    ['an unparsable letter spacing', NaN, 'abcd', 25],
  ])('measures text with %s', (_desc, spacing, text, expected) => {
    expect(getTextMeasurer(canvasContext, spacing)(text)).toBe(expected);
  });

  it('sizes the column to fit the widest value with letter spacing', () => {
    const measureText = getTextMeasurer(canvasContext, 0.15);
    const value = 'example_string_that_gets_clipped';
    // 30 characters of 6.25px and two of 3px, plus 0.15px spacing for each
    // of the 32 is 198.3px, rounded up, plus 16px padding and the 1px border.
    expect(getColumnWidth(column, [{c: value}], measureText, 0, 200)).toBe(199 + 17);
  });

  it('uses the widest value rather than the longest', () => {
    const measureText = getTextMeasurer(canvasContext, 0);
    const rows = [{c: 'iiiiiiiiiiiiiiiiiiii'}, {c: 'WWWWWWWWWWWW'}, {c: null}];
    expect(getColumnWidth(column, rows, measureText, 0, 200)).toBe(132 + 17);
  });

  it.each([
    ['the maximum column width', 'W'.repeat(30), 100, 100],
    ['the header width', 'i', 0, HEADER_WIDTH],
  ])('limits the width by %s', (_desc, value, maxWidth, expected) => {
    const measureText = getTextMeasurer(canvasContext, 0);
    expect(getColumnWidth(column, [{c: value}], measureText, maxWidth, 200)).toBe(expected);
  });

  it('sizes by the header alone when sized by column name', () => {
    const measureText = getTextMeasurer(canvasContext, 0);
    expect(getColumnWidth(column, [{c: 'W'.repeat(30)}], measureText, 'by_name', 200))
      .toBe(HEADER_WIDTH);
  });
});
