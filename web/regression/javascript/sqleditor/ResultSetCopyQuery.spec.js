/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The SQL button on the Data Output toolbar shows the query that produced the
// result set in a popup. The popup takes the focus when it opens, keeps Tab
// inside it, and closes on Escape or a click outside it.

jest.mock('sources/url_for', () => ({
  __esModule: true,
  default: jest.fn((endpoint) => `/mock/${endpoint}`),
}));

jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', () => {
  const React = require('react');
  return {
    QueryToolContext: React.createContext(null),
    QueryToolConnectionContext: React.createContext(null),
    QueryToolEventsContext: React.createContext(null),
  };
});

// Like the real editor, render the focusable query text followed by a closed
// dialog that stays in the DOM with visibility hidden, and that, like the find
// and go to line dialogs, handles Escape with preventDefault() alone. Keep the
// callback the editor calls when one of those dialogs opens or closes.
let mockOnDialogToggle;
jest.mock('../../../pgadmin/static/js/components/ReactCodeMirror', () => {
  const React = require('react');
  return {
    __esModule: true,
    default: ({ value, onDialogToggle }) => {
      mockOnDialogToggle = onDialogToggle;
      return React.createElement(React.Fragment, null,
        React.createElement('div', { tabIndex: 0, 'data-test': 'query-text' }, value),
        React.createElement('div', {
          tabIndex: 0, style: { visibility: 'hidden' }, 'data-test': 'editor-dialog',
          onKeyDown: (e) => { if(e.key === 'Escape') e.preventDefault(); },
        }),
      );
    },
  };
});

jest.mock('../../../pgadmin/static/js/components/JsonEditor', () => ({
  __esModule: true,
  default: () => null,
}));

jest.mock('../../../pgadmin/static/js/clipboard', () => ({
  copyToClipboard: jest.fn(),
}));

import { render, fireEvent, screen, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import Theme from 'sources/Theme';
import { copyToClipboard } from '../../../pgadmin/static/js/clipboard';
import { QueryToolContext, QueryToolEventsContext } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { ResultSetToolbar } from '../../../pgadmin/tools/sqleditor/static/js/components/sections/ResultSetToolbar';

describe('ResultSetToolbar SQL query popup', () => {
  const query = 'SELECT * FROM pg_class';

  const renderToolbar = () => {
    const eventBus = {
      fireEvent: jest.fn(),
      registerListener: jest.fn(),
      deregisterListener: jest.fn(),
    };
    const queryToolCtx = {
      preferences: { sqleditor: {} },
      mainContainerRef: { current: document.createElement('div') },
    };
    return render(
      <Theme>
        <QueryToolContext.Provider value={queryToolCtx}>
          <QueryToolEventsContext.Provider value={eventBus}>
            <ResultSetToolbar query={query} canEdit={false} canInsert={false}
              totalRowCount={0} pagination={{}} />
          </QueryToolEventsContext.Provider>
        </QueryToolContext.Provider>
      </Theme>
    );
  };

  const getPopup = () => document.body.querySelector('[role="dialog"]');
  const getCopyBtn = () => document.body.querySelector('button[data-label="Copy SQL"]');

  const openPopup = () => {
    const { container } = renderToolbar();
    fireEvent.click(container.querySelector('#sql-query'));
    return document.body.querySelector('button[data-label="Copy SQL"]');
  };

  it('copies the query and keeps the popup open', async () => {
    copyToClipboard.mockResolvedValue(true);
    const copyBtn = openPopup();
    expect(copyBtn).not.toBeNull();
    await act(async () => { fireEvent.click(copyBtn); });

    expect(copyToClipboard).toHaveBeenCalledWith(query);
    expect(screen.getByText(query)).toBeInTheDocument();
    expect(document.body.querySelector('button[data-label="Copied!"]')).not.toBeNull();
  });

  it('does not report success when the clipboard write fails', async () => {
    copyToClipboard.mockResolvedValue(false);
    const copyBtn = openPopup();
    await act(async () => { fireEvent.click(copyBtn); });

    expect(document.body.querySelector('button[data-label="Copy SQL"]')).not.toBeNull();
    expect(document.body.querySelector('button[data-label="Copied!"]')).toBeNull();
  });

  it('hides the copy button whilst a dialog of the editor covers it', async () => {
    const user = userEvent.setup();
    const { container } = renderToolbar();
    const sqlBtn = container.querySelector('#sql-query');
    act(() => { sqlBtn.focus(); });
    await user.keyboard('{Enter}');
    expect(getCopyBtn()).not.toBeNull();

    act(() => { mockOnDialogToggle(true); });
    expect(getCopyBtn()).toBeNull();
    // Tab skips the hidden button.
    const queryText = getPopup().querySelector('[data-test="query-text"]');
    act(() => { queryText.focus(); });
    await user.tab();
    expect(document.activeElement).toBe(queryText);

    act(() => { mockOnDialogToggle(false); });
    await user.tab();
    expect(document.activeElement).toBe(getCopyBtn());
  });

  it('moves the focus into the popup when opened from the keyboard and keeps Tab inside it', async () => {
    const user = userEvent.setup();
    const { container } = renderToolbar();
    const sqlBtn = container.querySelector('#sql-query');
    act(() => { sqlBtn.focus(); });
    await user.keyboard('{Enter}');

    const popup = getPopup();
    expect(popup).not.toBeNull();
    expect(sqlBtn).toHaveAttribute('aria-expanded', 'true');
    expect(popup.contains(document.activeElement)).toBe(true);

    const queryText = popup.querySelector('[data-test="query-text"]');
    await user.tab();
    expect(document.activeElement).toBe(getCopyBtn());
    await user.tab();
    expect(document.activeElement).toBe(queryText);
    // Tab wraps past the hidden dialog in both directions.
    await user.tab();
    expect(document.activeElement).toBe(getCopyBtn());
    await user.tab({shift: true});
    expect(document.activeElement).toBe(queryText);
    expect(getPopup()).not.toBeNull();
  });

  it('closes on Escape and returns the focus to the SQL button', async () => {
    const user = userEvent.setup();
    const { container } = renderToolbar();
    const sqlBtn = container.querySelector('#sql-query');
    act(() => { sqlBtn.focus(); });
    await user.keyboard('{Enter}');
    await user.tab();
    expect(document.activeElement).toBe(getCopyBtn());

    await user.keyboard('{Escape}');
    expect(getPopup()).toBeNull();
    expect(document.activeElement).toBe(sqlBtn);
    expect(sqlBtn).toHaveAttribute('aria-expanded', 'false');
  });

  it('stays open when Escape closes a dialog of the editor inside it', async () => {
    const user = userEvent.setup();
    const { container } = renderToolbar();
    const sqlBtn = container.querySelector('#sql-query');
    act(() => { sqlBtn.focus(); });
    await user.keyboard('{Enter}');

    fireEvent.keyDown(getPopup().querySelector('[data-test="editor-dialog"]'), {key: 'Escape'});
    expect(getPopup()).not.toBeNull();
    expect(sqlBtn).toHaveAttribute('aria-expanded', 'true');
  });

  it('moves back inside the window when it or the window resizes past its right edge', () => {
    // Other parts of the toolbar watch their sizes too.
    const observers = [];
    const origObserver = global.ResizeObserver;
    global.ResizeObserver = jest.fn((cb) => {
      const observer = {cb, observe: jest.fn(), disconnect: jest.fn()};
      observers.push(observer);
      return observer;
    });
    Object.defineProperty(document.documentElement, 'clientWidth', {value: 560, configurable: true});
    try {
      const { unmount } = renderToolbar();
      fireEvent.click(document.body.querySelector('#sql-query'));
      const popup = getPopup();
      const observer = observers.find((o)=>o.observe.mock.calls.some(([ele])=>ele === popup));
      expect(observer).toBeDefined();
      const onResize = observer.cb;

      // 10px clear of the right edge already, so it stays where it is.
      Object.defineProperty(popup, 'offsetLeft', {value: 150});
      let right = 550;
      popup.getBoundingClientRect = () => ({right});
      popup.style.left = '150px';
      onResize();
      expect(popup.style.left).toBe('150px');

      // The editor's dialogs at its right would be cut off by the window.
      right = 619;
      onResize();
      expect(popup.style.left).toBe('81px');

      // Wider than the window, so it starts at the left edge.
      right = 750;
      onResize();
      expect(popup.style.left).toBe('0px');

      // The window narrows without the popup changing size.
      popup.style.left = '150px';
      right = 619;
      fireEvent(window, new Event('resize'));
      expect(popup.style.left).toBe('81px');

      unmount();
      expect(observer.disconnect).toHaveBeenCalled();
      popup.style.left = '150px';
      fireEvent(window, new Event('resize'));
      expect(popup.style.left).toBe('150px');
    } finally {
      global.ResizeObserver = origObserver;
      delete document.documentElement.clientWidth;
    }
  });

  it('closes on a click outside it, and the SQL button still toggles it', async () => {
    const user = userEvent.setup();
    const { container } = renderToolbar();
    const sqlBtn = container.querySelector('#sql-query');

    await user.click(sqlBtn);
    expect(getPopup()).not.toBeNull();
    await user.click(getPopup());
    expect(getPopup()).not.toBeNull();
    // A click on an area that cannot take the focus returns it to the button.
    await user.click(document.body);
    expect(getPopup()).toBeNull();
    expect(document.activeElement).toBe(sqlBtn);

    // A click on another control leaves the focus on that control.
    const otherBtn = Array.from(container.querySelectorAll('button'))
      .find((btn)=>btn !== sqlBtn && !btn.disabled);
    await user.click(sqlBtn);
    expect(getPopup()).not.toBeNull();
    await user.click(otherBtn);
    expect(getPopup()).toBeNull();
    expect(document.activeElement).toBe(otherBtn);

    await user.click(sqlBtn);
    expect(getPopup()).not.toBeNull();
    await user.click(sqlBtn);
    expect(getPopup()).toBeNull();
  });
});
