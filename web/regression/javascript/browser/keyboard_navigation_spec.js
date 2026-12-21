/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// keyboard.js reaches pgadmin.js by relative path, which skips the
// sources/pgadmin alias that maps to the fake, so point it there explicitly.
jest.mock('../../../pgadmin/static/js/pgadmin', () =>
  jest.requireActual('../fake_pgadmin'));

import pgAdmin from 'sources/pgadmin';
import '../../../pgadmin/browser/static/js/keyboard';
import * as keyShort from '../../../pgadmin/static/js/keyboard_shortcuts';
import hotkeys from 'hotkeys-js';

// Cycling between workspace tabs must stay in the workspace: the object
// explorer is a tab-set of its own, and the SQL editor, ERD and Schema Diff
// each render a nested DockLayout whose own tabs carry the same
// dock-tab-active class (issue #7232).
describe('keyboardNavigation.bindRightPanel', () => {
  const shortcutObj = {
    tabbed_panel_forward: 'ctrl+alt+pagedown',
    tabbed_panel_backward: 'ctrl+alt+pageup',
    close_tab_panel: 'shift+alt+w',
  };

  const tabBtn = (id, isActive) => {
    const tab = document.createElement('div');
    tab.className = isActive ? 'dock-tab dock-tab-active' : 'dock-tab';
    const btn = document.createElement('div');
    btn.className = 'dock-tab-btn';
    btn.id = `rc-dock-tab-btn-${id}`;
    tab.appendChild(btn);
    return tab;
  };

  const panel = (tabs) => {
    const el = document.createElement('div');
    el.className = 'dock-panel';
    tabs.forEach((tab) => el.appendChild(tab));
    return el;
  };

  /* A workspace holding the object explorer, three workspace tabs and, inside
   * the active workspace tab, a tool with its own dock layout. */
  const buildLayout = ({activeWorkspaceTab = 'id-dashboard'} = {}) => {
    const root = document.createElement('div');
    root.id = 'root';

    const topLayout = document.createElement('div');
    topLayout.className = 'dock-layout';
    root.appendChild(topLayout);

    topLayout.appendChild(panel([tabBtn('id-object-explorer', true)]));

    const workspaceTabs = ['id-dashboard', 'id-properties', 'id-sql'].map(
      (id) => tabBtn(id, id === activeWorkspaceTab));
    const workspacePanel = panel(workspaceTabs);
    topLayout.appendChild(workspacePanel);

    // The tool's own dock layout, nested inside the workspace panel exactly
    // as the SQL editor's is.
    const innerLayout = document.createElement('div');
    innerLayout.className = 'dock-layout';
    innerLayout.appendChild(panel([
      tabBtn('id-dataoutput', true),
      tabBtn('id-messages', false),
    ]));
    workspacePanel.appendChild(innerLayout);

    document.body.appendChild(root);
    return {root, workspacePanel};
  };

  let focusTabSpy;

  beforeEach(() => {
    document.body.innerHTML = '';
    pgAdmin.Browser.keyboardNavigation.keyboardShortcut = shortcutObj;
    focusTabSpy = jest.spyOn(
      pgAdmin.Browser.keyboardNavigation, '_focusTab'
    ).mockImplementation(() => {});
  });

  afterEach(() => {
    focusTabSpy.mockRestore();
    document.body.innerHTML = '';
  });

  it('cycles the workspace tabs, not a tool\'s nested tabs', () => {
    buildLayout();

    pgAdmin.Browser.keyboardNavigation.bindRightPanel(
      new Event('keydown'), {key: shortcutObj.tabbed_panel_forward});

    expect(focusTabSpy).toHaveBeenCalled();
    const [tabs, activeIdx] = focusTabSpy.mock.calls[0];
    const ids = tabs.map((tab) => tab.id);

    expect(ids).toEqual([
      'rc-dock-tab-btn-id-dashboard',
      'rc-dock-tab-btn-id-properties',
      'rc-dock-tab-btn-id-sql',
    ]);
    // Neither the nested tool tabs nor the object explorer may take part.
    expect(ids).not.toContain('rc-dock-tab-btn-id-dataoutput');
    expect(ids).not.toContain('rc-dock-tab-btn-id-object-explorer');
    expect(tabs[activeIdx].id).toBe('rc-dock-tab-btn-id-dashboard');
  });

  it('starts from whichever workspace tab is active', () => {
    buildLayout({activeWorkspaceTab: 'id-sql'});

    pgAdmin.Browser.keyboardNavigation.bindRightPanel(
      new Event('keydown'), {key: shortcutObj.tabbed_panel_backward});

    const [tabs, activeIdx] = focusTabSpy.mock.calls[0];
    expect(tabs[activeIdx].id).toBe('rc-dock-tab-btn-id-sql');
  });

  /* The selection must not depend on where the nested layout happens to sit
   * in the DOM: rc-dock is free to order panels as it likes, and an inner
   * layout appearing first would otherwise win the search for the active
   * tab and cycle a tool's own tabs. */
  it('ignores nested tool tabs even when they come first in the DOM', () => {
    const root = document.createElement('div');
    root.id = 'root';
    const topLayout = document.createElement('div');
    topLayout.className = 'dock-layout';
    root.appendChild(topLayout);

    const innerLayout = document.createElement('div');
    innerLayout.className = 'dock-layout';
    innerLayout.appendChild(panel([
      tabBtn('id-dataoutput', true),
      tabBtn('id-messages', false),
    ]));
    topLayout.appendChild(innerLayout);

    topLayout.appendChild(panel([tabBtn('id-object-explorer', true)]));
    topLayout.appendChild(panel([
      tabBtn('id-dashboard', false),
      tabBtn('id-sql', true),
    ]));
    document.body.appendChild(root);

    pgAdmin.Browser.keyboardNavigation.bindRightPanel(
      new Event('keydown'), {key: shortcutObj.tabbed_panel_forward});

    expect(focusTabSpy).toHaveBeenCalled();
    const [tabs, activeIdx] = focusTabSpy.mock.calls[0];
    const ids = tabs.map((tab) => tab.id);
    expect(ids).toEqual([
      'rc-dock-tab-btn-id-dashboard',
      'rc-dock-tab-btn-id-sql',
    ]);
    expect(tabs[activeIdx].id).toBe('rc-dock-tab-btn-id-sql');
  });

  it('does nothing when only the object explorer is present', () => {
    const root = document.createElement('div');
    root.id = 'root';
    const topLayout = document.createElement('div');
    topLayout.className = 'dock-layout';
    topLayout.appendChild(panel([tabBtn('id-object-explorer', true)]));
    root.appendChild(topLayout);
    document.body.appendChild(root);

    pgAdmin.Browser.keyboardNavigation.bindRightPanel(
      new Event('keydown'), {key: shortcutObj.tabbed_panel_forward});

    expect(focusTabSpy).not.toHaveBeenCalled();
  });

  it('closes the last tab of a tab-set', () => {
    focusTabSpy.mockRestore();
    const {root, workspacePanel} = buildLayout();
    workspacePanel.remove();
    const topLayout = root.querySelector('.dock-layout');
    const onlyTab = tabBtn('id-schema-diff-1', true);
    onlyTab.firstChild.id = 'rc-tabs-3-tab-id-schema-diff-1';
    topLayout.appendChild(panel([onlyTab]));
    const docker = pgAdmin.Browser.docker;
    const savedDefault = docker.default_workspace;
    docker.default_workspace = {close: jest.fn()};

    try {
      pgAdmin.Browser.keyboardNavigation.bindRightPanel(
        new Event('keydown'), {key: shortcutObj.close_tab_panel});
      expect(docker.default_workspace.close)
        .toHaveBeenCalledWith('id-schema-diff-1');
    } finally {
      docker.default_workspace = savedDefault;
    }
  });

  /* A workspace split into two tab-sets must cycle the one holding the
   * keyboard focus. Tool iframes live in #layout-portal outside the dock
   * layout, so focus in one is traced back through its placeholder. */
  describe('with the workspace split', () => {
    let secondPanel;

    beforeEach(() => {
      const {root} = buildLayout();
      secondPanel = panel([
        tabBtn('id-psql-1', true),
        tabBtn('id-psql-2', false),
      ]);
      root.querySelector('.dock-layout').appendChild(secondPanel);
    });

    const cycledIds = () => {
      pgAdmin.Browser.keyboardNavigation.bindRightPanel(
        new Event('keydown'), {key: shortcutObj.tabbed_panel_forward});
      expect(focusTabSpy).toHaveBeenCalled();
      return focusTabSpy.mock.calls[0][0].map((tab) => tab.id);
    };

    it('uses the first tab-set when the focus is elsewhere', () => {
      expect(cycledIds()).toContain('rc-dock-tab-btn-id-dashboard');
    });

    it('uses the tab-set holding the focus', () => {
      const input = document.createElement('input');
      secondPanel.appendChild(input);
      input.focus();

      expect(cycledIds()).toEqual([
        'rc-dock-tab-btn-id-psql-1',
        'rc-dock-tab-btn-id-psql-2',
      ]);
    });

    it('finds the tab-set of a focused tool iframe', () => {
      const placeholder = document.createElement('div');
      placeholder.dataset.target = 'id-psql-1-frame';
      secondPanel.appendChild(placeholder);
      const portal = document.createElement('div');
      portal.id = 'layout-portal';
      const iframe = document.createElement('iframe');
      iframe.id = 'id-psql-1-frame';
      portal.appendChild(iframe);
      document.body.appendChild(portal);
      iframe.focus();
      expect(document.activeElement).toBe(iframe);

      expect(cycledIds()).toEqual([
        'rc-dock-tab-btn-id-psql-1',
        'rc-dock-tab-btn-id-psql-2',
      ]);
    });

    it('steps out of a tool\'s nested dock layout', () => {
      const innerLayout = document.createElement('div');
      innerLayout.className = 'dock-layout';
      const innerPanel = panel([tabBtn('id-psql-output', true)]);
      const input = document.createElement('input');
      innerPanel.appendChild(input);
      innerLayout.appendChild(innerPanel);
      secondPanel.appendChild(innerLayout);
      input.focus();

      expect(cycledIds()).toEqual([
        'rc-dock-tab-btn-id-psql-1',
        'rc-dock-tab-btn-id-psql-2',
      ]);
    });
  });

  /* In the workspace layout every workspace has a top-level dock layout of
   * its own and only the current one is shown. The Default workspace's
   * always comes first in the DOM, so with Schema Diff shown the shortcut
   * must use the Schema Diff layout rather than the first one it finds. */
  describe('with another workspace shown', () => {
    const docker = pgAdmin.Browser.docker;
    let schemaDiffLayout;

    beforeEach(() => {
      const {root} = buildLayout();
      schemaDiffLayout = document.createElement('div');
      schemaDiffLayout.className = 'dock-layout';
      schemaDiffLayout.appendChild(panel([
        tabBtn('id-schema-diff-1', true),
        tabBtn('id-schema-diff-2', false),
      ]));
      root.appendChild(schemaDiffLayout);

      docker.schema_diff_workspace = {
        layoutObj: {getRootElement: () => schemaDiffLayout},
        close: jest.fn(),
      };
      docker.currentWorkspace = 'schema_diff_workspace';
    });

    afterEach(() => {
      delete docker.schema_diff_workspace;
      delete docker.currentWorkspace;
    });

    it('cycles the tabs of the current workspace', () => {
      pgAdmin.Browser.keyboardNavigation.bindRightPanel(
        new Event('keydown'), {key: shortcutObj.tabbed_panel_forward});

      expect(focusTabSpy).toHaveBeenCalled();
      const [tabs, activeIdx] = focusTabSpy.mock.calls[0];
      expect(tabs.map((tab) => tab.id)).toEqual([
        'rc-dock-tab-btn-id-schema-diff-1',
        'rc-dock-tab-btn-id-schema-diff-2',
      ]);
      expect(tabs[activeIdx].id).toBe('rc-dock-tab-btn-id-schema-diff-1');
    });

    // close_tab_panel takes the panel id from the button id rc-tabs gives
    // it, whose counter can have any number of digits.
    it.each([
      'rc-tabs-1-tab-id-schema-diff-1',
      'rc-tabs-10-tab-id-schema-diff-1',
    ])('closes the tab through the current workspace (%s)', (btnId) => {
      focusTabSpy.mockRestore();
      schemaDiffLayout.querySelector('.dock-tab-active .dock-tab-btn').id =
        btnId;

      pgAdmin.Browser.keyboardNavigation.bindRightPanel(
        new Event('keydown'), {key: shortcutObj.close_tab_panel});

      expect(docker.schema_diff_workspace.close)
        .toHaveBeenCalledWith('id-schema-diff-1');
    });
  });
});

/* Tools such as the Query Tool run in an iframe and pass the shortcuts they
 * catch to the main window, which must see the same shortcut string it bound
 * (issue #10985). */
describe('keyboardNavigation.triggerIframeEventsBroadcast', () => {
  const nav = pgAdmin.Browser.keyboardNavigation;
  let parentPostMessage, parentSpy, isMacSpy;

  beforeEach(() => {
    isMacSpy = jest.spyOn(keyShort, 'isMac');
    parentPostMessage = jest.fn();
    parentSpy = jest.spyOn(window, 'parent', 'get')
      .mockReturnValue({postMessage: parentPostMessage});
    nav.shortcutsString = 'alt+meta+arrowright,ctrl+alt+pagedown';
  });

  afterEach(() => {
    parentSpy.mockRestore();
    isMacSpy.mockRestore();
  });

  const keyEvent = (init) => new KeyboardEvent('keydown', init);
  const sent = (shortcut) => [
    {type: 'pgadmin-iframe-shortcut', shortcut}, window.location.origin,
  ];

  it.each([
    ['Cmd on macOS', true,
      {key: 'ArrowRight', altKey: true, metaKey: true}, 'alt+meta+arrowright'],
    ['Ctrl on macOS', true,
      {key: 'PageDown', altKey: true, ctrlKey: true}, 'alt+ctrl+pagedown'],
    ['Ctrl elsewhere', false,
      {key: 'PageDown', altKey: true, ctrlKey: true}, 'alt+ctrl+pagedown'],
    ['the Windows key elsewhere', false,
      {key: 'ArrowRight', altKey: true, metaKey: true}, 'alt+arrowright'],
  ])('sends a shortcut using %s', (_label, mac, init, expected) => {
    isMacSpy.mockReturnValue(mac);

    expect(nav.triggerIframeEventsBroadcast(keyEvent(init))).toBe(true);
    expect(parentPostMessage).toHaveBeenCalledWith(...sent(expected));
  });

  it('recognises a Cmd shortcut as one of pgAdmin\'s own', () => {
    isMacSpy.mockReturnValue(true);

    expect(nav.triggerIframeEventsBroadcast(keyEvent(
      {key: 'ArrowRight', altKey: true, metaKey: true}), true)).toBe(true);
    expect(nav.triggerIframeEventsBroadcast(keyEvent(
      {key: 'ArrowLeft', altKey: true, metaKey: true}), true)).toBe(false);
    expect(parentPostMessage).toHaveBeenCalledTimes(1);
  });

  // A tool opened in its own browser tab handles its shortcuts itself, so
  // sending them on would run each one twice.
  it('sends nothing from a top-level page', () => {
    parentSpy.mockReturnValue(window);
    const selfPostMessage = jest.spyOn(window, 'postMessage');

    expect(nav.triggerIframeEventsBroadcast(keyEvent(
      {key: 'PageDown', altKey: true, ctrlKey: true}))).toBe(true);
    expect(selfPostMessage).not.toHaveBeenCalled();
    selfPostMessage.mockRestore();
  });
});

/* The main window acts only on shortcuts posted by its own tool iframes.
 * They used to go over a BroadcastChannel, which reached every pgAdmin page
 * open in the browser, so a shortcut pressed in one page's tool also cycled
 * or closed tabs in the others (issue #7232). */
describe('keyboardNavigation iframe shortcut listener', () => {
  const nav = pgAdmin.Browser.keyboardNavigation;
  let addListenerSpy, triggerSpy;

  beforeAll(() => {
    addListenerSpy = jest.spyOn(window, 'addEventListener');
    nav.init();
    nav.init();
  });

  afterAll(() => {
    addListenerSpy.mockRestore();
  });

  beforeEach(() => {
    triggerSpy = jest.spyOn(hotkeys, 'trigger').mockImplementation(() => {});
  });

  afterEach(() => {
    triggerSpy.mockRestore();
  });

  const post = (data, origin = window.location.origin) => {
    window.dispatchEvent(new MessageEvent('message', {data, origin}));
  };

  it('is added once however often init runs', () => {
    expect(addListenerSpy.mock.calls.filter(([type]) => type === 'message'))
      .toHaveLength(1);
  });

  it('triggers a shortcut posted by a tool iframe', () => {
    post({type: 'pgadmin-iframe-shortcut', shortcut: 'alt+ctrl+pagedown'});

    expect(triggerSpy).toHaveBeenCalledTimes(1);
    expect(triggerSpy).toHaveBeenCalledWith('alt+ctrl+pagedown');
  });

  it.each([
    ['from another origin', {type: 'pgadmin-iframe-shortcut',
      shortcut: 'alt+ctrl+pagedown'}, 'https://other.example.com'],
    ['of another type', {type: 'something-else',
      shortcut: 'alt+ctrl+pagedown'}, undefined],
    ['that is a bare string', 'alt+ctrl+pagedown', undefined],
    ['without a shortcut string', {type: 'pgadmin-iframe-shortcut',
      shortcut: {}}, undefined],
  ])('ignores a message %s', (_label, data, origin) => {
    post(data, origin);

    expect(triggerSpy).not.toHaveBeenCalled();
  });
});

/* Only the main window acts on a shortcut posted to it. A tool iframe that
 * passed one on would send it straight back out, and hotkeys-js 4.1 gives a
 * triggered handler a full keyboard event, so the copy is a valid shortcut:
 * with two or more tools open they echoed each shortcut back and forth and
 * the main window cycled its tabs endlessly (issue #11149). */
describe('keyboardNavigation iframe shortcut listener in a tool iframe', () => {
  const nav = pgAdmin.Browser.keyboardNavigation;
  const shortcut = 'alt+ctrl+pagedown';
  let parentPostMessage, parentSpy;

  beforeAll(() => {
    nav.init();
  });

  beforeEach(() => {
    parentPostMessage = jest.fn();
    parentSpy = jest.spyOn(window, 'parent', 'get')
      .mockReturnValue({postMessage: parentPostMessage});
    nav.shortcutsString = shortcut;
    nav.setupIframeEventsBroadcast();
  });

  afterEach(() => {
    hotkeys.unbind();
    parentSpy.mockRestore();
  });

  it('passes on a shortcut its own handler is given', () => {
    hotkeys.trigger(shortcut);

    expect(parentPostMessage).toHaveBeenCalledTimes(1);
    expect(parentPostMessage).toHaveBeenCalledWith(
      {type: 'pgadmin-iframe-shortcut', shortcut}, window.location.origin);
  });

  it('does not pass on a shortcut posted to it', () => {
    window.dispatchEvent(new MessageEvent('message', {
      data: {type: 'pgadmin-iframe-shortcut', shortcut},
      origin: window.location.origin,
    }));

    expect(parentPostMessage).not.toHaveBeenCalled();
  });
});
