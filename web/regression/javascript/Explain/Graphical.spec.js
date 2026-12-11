/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { render } from '@testing-library/react';

import { Multitext } from '../../../pgadmin/static/js/Explain/Graphical';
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
