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
