/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { fireEvent, render } from '@testing-library/react';
import '@testing-library/jest-dom';

import Graphical, { Multitext } from '../../../pgadmin/static/js/Explain/Graphical';
import { withTheme } from '../fake_theme';

const ThemedMultitext = withTheme(Multitext);

function renderedLines(label) {
  const { container } = render(
    <svg>
      <ThemedMultitext currentXpos={0} currentYpos={0} label={label}
        maxWidth={150} />
    </svg>
  );
  return [...container.querySelectorAll('tspan')].map((t)=>t.textContent);
}

describe('Explain Graphical Multitext', () => {
  it.each([
    ['consecutive spaces', 'Seq Scan on public.my  table'],
    ['a leading space', ' my table'],
    ['a trailing space', 'my table '],
    ['only spaces', '   '],
  ])('renders a label with %s without throwing', (_desc, label) => {
    const lines = renderedLines(label);
    expect(lines.join(' ').split(' ').filter(Boolean))
      .toEqual(label.split(' ').filter(Boolean));
  });

  it('keeps every character of a long word exactly once', () => {
    // 8px per letter, measured on the 52 letters of the alphabet.
    const getBBox = SVGElement.prototype.getBBox;
    SVGElement.prototype.getBBox = ()=>({width: 52 * 8});

    try {
      for (let length = 1; length <= 60; length++) {
        const word = 'abcdefghij'.repeat(6).slice(0, length);
        expect(renderedLines(word).map((l)=>l.replace(/-$/, '')).join('')).toBe(word);
      }
      expect(renderedLines('abcdefghij'.repeat(6)).length).toBeGreaterThan(1);
    } finally {
      SVGElement.prototype.getBBox = getBBox;
    }
  });
});

describe('Explain Graphical node details', () => {
  it('displays I/O statistics for a scan node', () => {
    const ThemedGraphical = withTheme(Graphical);
    const planData = {
      width: 400,
      height: 250,
      Plan: {
        xpos: -200,
        ypos: 0,
        image: 'seqscan.svg',
        image_text: 'Seq Scan',
        Plans: [],
        'Average Prefetch Distance': 1.25,
        'Prefetch Capacity': 16,
      },
    };

    const {container, getByRole} = render(<ThemedGraphical planData={planData} ctx={{arrows: {}}} />);
    fireEvent.click(container.querySelector('svg image'));

    expect(getByRole('row', {name: 'Average Prefetch Distance 1.25'})).toBeInTheDocument();
    expect(getByRole('row', {name: 'Prefetch Capacity 16'})).toBeInTheDocument();
  });
});

describe('Explain Graphical one-time filter', () => {
  it.each([
    ['a false filter', 'false', 'One-Time Filter: false'],
    ['a long filter shortened', '(CURRENT_USER = \'some_database_user\'::name)',
      'One-Time Filter: (CURRENT_USER = \'some_datab...'],
    ['nothing when there is no filter', undefined, undefined],
  ])('shows %s', (_desc, filter, expected) => {
    const ThemedGraphical = withTheme(Graphical);
    const planData = {
      width: 400,
      height: 250,
      Plan: {
        xpos: -200,
        ypos: 0,
        image: 'ex_result.svg',
        image_text: 'Result',
        Plans: [],
        ...(filter && {'One-Time Filter': filter}),
      },
    };

    const {container} = render(<ThemedGraphical planData={planData} ctx={{arrows: {}}} />);
    const labels = [...container.querySelectorAll('svg text')]
      .map((t)=>[...t.querySelectorAll('tspan')].map((l)=>l.textContent).join(' '));

    expect(labels).toEqual(expected ? ['Result', expected] : ['Result']);
  });
});
