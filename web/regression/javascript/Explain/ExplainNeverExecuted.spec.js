/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { fireEvent, render, screen } from '@testing-library/react';
import '@testing-library/jest-dom';
import Explain from '../../../pgadmin/static/js/Explain';
import { withTheme } from '../fake_theme';

jest.mock('sources/url_for', () => ({
  __esModule: true,
  default: jest.fn((endpoint) => `/mock/${endpoint}`),
}));

jest.mock('../../../pgadmin/static/js/api_instance', () => ({
  __esModule: true,
  default: () => ({ get: () => Promise.resolve({ data: {} }) }),
}));

const ThemedExplain = withTheme(Explain);

/*
 * EXPLAIN (ANALYZE, FORMAT JSON)
 * SELECT * FROM pg_class WHERE now() < '2000-01-01';
 *
 * The filter is false, so PostgreSQL never executes the Seq Scan.
 */
const plan = {
  'Plan': {
    'Node Type': 'Result',
    'Startup Cost': 0.01,
    'Total Cost': 18.16,
    'Plan Rows': 415,
    'Actual Startup Time': 0.004,
    'Actual Total Time': 0.004,
    'Actual Rows': 0,
    'Actual Loops': 1,
    'One-Time Filter': '(now() < \'2000-01-01 00:00:00+00\'::timestamp with time zone)',
    'Plans': [
      {
        'Node Type': 'Seq Scan',
        'Parent Relationship': 'Outer',
        'Relation Name': 'pg_class',
        'Alias': 'pg_class',
        'Startup Cost': 0.01,
        'Total Cost': 18.16,
        'Plan Rows': 415,
        'Actual Startup Time': 0,
        'Actual Total Time': 0,
        'Actual Rows': 0,
        'Actual Loops': 0,
      },
    ],
  },
  'Planning Time': 0.1,
  'Execution Time': 0.02,
};

function tableRows() {
  return [...document.querySelectorAll('tr')].map(
    (tr) => [...tr.querySelectorAll('td')].map((td) => td.textContent.trim())
  );
}

describe('Explain of a node that was never executed', () => {
  beforeEach(() => {
    render(<ThemedExplain plans={[plan]} />);
  });

  it('shows no time for it in the Analysis tab', () => {
    fireEvent.click(screen.getByRole('tab', { name: 'Analysis' }));
    const neverExecuted = tableRows().find((row) => row[2]?.startsWith('Seq Scan on pg_class'));

    expect(neverExecuted.slice(3, 5)).toEqual(['0', '0']);
  });

  it('does not count a share of the time for it in the Statistics tab', () => {
    fireEvent.click(screen.getByRole('tab', { name: 'Statistics' }));
    const shares = tableRows().flat().filter((cell) => cell.endsWith('%'));

    expect(shares.length).toBeGreaterThan(0);
    shares.forEach((share) => expect(parseFloat(share)).toBeLessThanOrEqual(100));
  });

  it('shows the row estimate factor of a node that returned no rows as 0', () => {
    fireEvent.click(screen.getByRole('tab', { name: 'Analysis' }));
    const result = tableRows().find((row) => row[2]?.startsWith('Result'));

    expect(result[5]).toMatch(/^↓\s*0$/);
  });
});
