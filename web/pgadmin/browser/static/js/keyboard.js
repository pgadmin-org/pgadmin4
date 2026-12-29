/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import _ from 'lodash';
import pgAdmin from '../../../static/js/pgadmin';
import hotkeys from 'hotkeys-js';
import * as commonUtils from '../../../static/js/utils';
import gettext from 'sources/gettext';
import pgWindow from 'sources/window';
import usePreferences from '../../../preferences/static/js/store';
import { SHOW_OBJECT_EXPLORER_EVENT, TOGGLE_OBJECT_EXPLORER_EVENT }
  from './constants';


const pgBrowser = pgAdmin.Browser = pgAdmin.Browser || {};

pgBrowser.keyboardNavigation = pgBrowser.keyboardNavigation || {};

hotkeys.filter = function () {
  return true;
};

// Message type used by a tool iframe to pass a shortcut to the page that
// contains it.
const IFRAME_SHORTCUT_MESSAGE = 'pgadmin-iframe-shortcut';

_.extend(pgBrowser.keyboardNavigation, {
  init: function() {
    // Shortcuts are posted to the parent window only, not over a
    // BroadcastChannel, which would also reach every other pgAdmin page open
    // in the browser and act on its tabs as well (issue #7232). Only the
    // main window acts on them: a tool iframe would pass the shortcut
    // straight back out, so two tools could echo it between them endlessly
    // (issue #11149).
    if (!this._iframeShortcutListener) {
      this._iframeShortcutListener = (ev) => {
        if (window.parent !== window ||
          ev.origin !== window.location.origin ||
          ev.data?.type !== IFRAME_SHORTCUT_MESSAGE ||
          typeof ev.data.shortcut !== 'string') {
          return;
        }
        hotkeys.trigger(ev.data.shortcut);
      };
      window.addEventListener('message', this._iframeShortcutListener);
    }

    usePreferences.subscribe((prefStore)=>{
      hotkeys.unbind();
      if (prefStore.version > 0) {
        this.keyboardShortcut = {
          ...(prefStore.getPreferences('browser', 'main_menu_file')?.value) && {'file_shortcut': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'main_menu_file')?.value)},
          ...(prefStore.getPreferences('browser', 'main_menu_object')?.value) && {'object_shortcut': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'main_menu_object')?.value)},
          ...(prefStore.getPreferences('browser', 'main_menu_tools')?.value) && {'tools_shortcut': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'main_menu_tools')?.value)},
          ...(prefStore.getPreferences('browser', 'main_menu_help')?.value) && {'help_shortcut': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'main_menu_help')?.value)},
          'left_tree_shortcut': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'browser_tree')?.value),
          'toggle_object_explorer': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'toggle_object_explorer')?.value),
          'tabbed_panel_backward': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'tabbed_panel_backward')?.value),
          'tabbed_panel_forward': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'tabbed_panel_forward')?.value),
          'sub_menu_query_tool': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'sub_menu_query_tool')?.value),
          'sub_menu_view_data': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'sub_menu_view_data')?.value),
          'sub_menu_search_objects': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'sub_menu_search_objects')?.value),
          'sub_menu_properties': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'sub_menu_properties')?.value),
          'sub_menu_create': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'sub_menu_create')?.value),
          'sub_menu_delete': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'sub_menu_delete')?.value),
          'sub_menu_refresh': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'sub_menu_refresh')?.value),
          'direct_debugging': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'direct_debugging')?.value),
          'add_grid_row': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'add_grid_row')?.value),
          'open_quick_search': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'open_quick_search')?.value),
          'close_tab_panel': commonUtils.parseShortcutValue(prefStore.getPreferences('browser', 'close_tab_panel')?.value),

        };
        this.shortcutMethods = {
          ...(prefStore.getPreferences('browser', 'main_menu_file')?.value) && {'bindMainMenu': {
            'shortcuts': [this.keyboardShortcut.file_shortcut,
              this.keyboardShortcut.object_shortcut, this.keyboardShortcut.tools_shortcut,
              this.keyboardShortcut.help_shortcut],
          }}, // Main menu
          'bindRightPanel': {'shortcuts': [this.keyboardShortcut.tabbed_panel_backward, this.keyboardShortcut.tabbed_panel_forward, this.keyboardShortcut.close_tab_panel]}, // Main window panels
          'bindLeftTree': {'shortcuts': this.keyboardShortcut.left_tree_shortcut}, // Main menu,
          'bindToggleObjectExplorer': {'shortcuts': this.keyboardShortcut.toggle_object_explorer}, // Collapse/restore the Object Explorer
          'bindSubMenuQueryTool': {'shortcuts': this.keyboardShortcut.sub_menu_query_tool}, // Sub menu - Open Query Tool,
          'bindSubMenuViewData': {'shortcuts': this.keyboardShortcut.sub_menu_view_data}, // Sub menu - Open View Data,
          'bindSubMenuSearchObjects': {'shortcuts': this.keyboardShortcut.sub_menu_search_objects}, // Sub menu - Open search objects,
          'bindSubMenuProperties': {'shortcuts': this.keyboardShortcut.sub_menu_properties}, // Sub menu - Edit Properties,
          'bindSubMenuCreate': {'shortcuts': this.keyboardShortcut.sub_menu_create}, // Sub menu - Create Object,
          'bindSubMenuDelete': {'shortcuts': this.keyboardShortcut.sub_menu_delete}, // Sub menu - Delete object,
          'bindSubMenuRefresh': {'shortcuts': this.keyboardShortcut.sub_menu_refresh, 'bindElem': '#tree'}, // Sub menu - Refresh object,
          'bindDirectDebugging': {'shortcuts': this.keyboardShortcut.direct_debugging}, // Sub menu - Direct Debugging
          'bindAddGridRow': {'shortcuts': this.keyboardShortcut.add_grid_row}, // Subnode Grid Add Row
          'bindOpenQuickSearch': {'shortcuts': this.keyboardShortcut.open_quick_search}, // Subnode Grid Refresh Row
        };
        this.shortcutsString=Object.values(this.shortcutMethods).map(i=>i.shortcuts).join(',');
        // Checks if the tab is iframe or not, if iframe then calls the function 'setupIframeEventsBroadcast'
        if (window.self != window.top) {
          this.setupIframeEventsBroadcast();
        } else {
          this.bindShortcuts();
        }
      }
    });
  },
  // Sends the pressed keyboard shortcut from an iframe to its parent. Returns
  // whether it was sent, which with checkShortcuts set means it is one of
  // pgAdmin's own shortcuts.
  triggerIframeEventsBroadcast: function(event,checkShortcuts=false){
    const shortcut = {
      alt:event?.altKey,
      shift:event?.shiftKey,
      control:event?.ctrlKey,
      // On macOS a shortcut configured with Cmd is stored with ctrl_is_meta
      // set, and parseShortcutValue only emits 'meta+' from that flag.
      ctrl_is_meta:event?.metaKey,
      key:{
        char:event?.key
      }
    };
    const currShortcutString = commonUtils.parseShortcutValue(shortcut);
    if (checkShortcuts && !this.shortcutsString.split(',').includes(currShortcutString)){
      return false;
    }
    // A tool opened in its own browser tab is the top window and handles
    // its shortcuts directly.
    if (window.parent !== window) {
      window.parent.postMessage(
        {type: IFRAME_SHORTCUT_MESSAGE, shortcut: currShortcutString},
        window.location.origin
      );
    }
    return true;
  },
  //listens to keyboard events and triggers the 'triggerIframeEventsBroadcast' for shortcuts
  setupIframeEventsBroadcast:function() {
    const self=this;
    hotkeys(self.shortcutsString,(event)=>{
      this.triggerIframeEventsBroadcast(event);
    });
  },
  bindShortcuts: function() {
    const self = this;
    _.each(self.shortcutMethods, (keyCombo, callback) => {
      self._bindWithHotkeys(keyCombo.shortcuts, self[callback]);
    });
  },
  _bindWithHotkeys: function(shortcuts, callback) {
    const self = this;
    hotkeys(shortcuts.toString(), function (event, combo) {
      if(!combo){
        combo = this;
      }
      callback.apply(self, [event, combo]);
    });
  },
  bindMainMenu: function(event, combo) {
    const shortcut_obj = this.keyboardShortcut;
    let menuLabel = null;
    switch (combo.key) {
    case shortcut_obj.file_shortcut:
      menuLabel = gettext('File');
      break;
    case shortcut_obj.object_shortcut:
      menuLabel = gettext('Object');
      break;
    case shortcut_obj.tools_shortcut:
      menuLabel = gettext('Tools');
      break;
    case shortcut_obj.help_shortcut:
      menuLabel = gettext('Help');
      break;
    default:
      break;
    }

    if(menuLabel) {
      document.querySelector(`div[data-test="app-menu-bar"] button[data-label="${menuLabel}"]`)?.click();
    }
  },
  bindRightPanel: function(event, combo) {
    const self = this;
    const shortcutObj = this.keyboardShortcut;
    const rootDock = document.getElementById('root');
    if (!rootDock) return;

    // Find the active workspace tab independently of where the keyboard focus
    // currently sits. Previously this relied on document.activeElement, which
    // breaks when focus is inside a tool's own (nested) dock layout - the SQL
    // editor, an ERD/Schema Diff canvas - or inside the PSQL iframe, because
    // the resolved tab id then belonged to the tool's inner tab rather than a
    // main workspace tab (issue #7232).
    //
    // rc-dock renders the object explorer and the workspace as separate
    // tab-sets, and each marks its own active tab with `dock-tab-active`, so
    // prefer the active tab that is not the object explorer.
    //
    // Only the outermost dock layout is considered. The SQL editor, ERD and
    // Schema Diff each render a DockLayout of their own inside a workspace
    // tab, and their active tabs (Data Output, Messages, Notifications and
    // so on) carry the same `dock-tab-active` class, so a search across the
    // whole tree can land on one of those and cycle a tool's inner tabs
    // instead of the workspace tabs it was asked to move between.
    //
    // In the workspace layout each workspace (Default, Query Tool, PSQL,
    // Schema Diff) has a top-level dock layout of its own, with all but the
    // current one hidden, so use the layout of the workspace being shown.
    // The first dock layout in the DOM is always the Default workspace's,
    // which would cycle the tabs of a hidden workspace instead.
    const topDockLayout =
      self._currentWorkspaceDocker()?.layoutObj?.getRootElement?.() ??
      rootDock.querySelector('.dock-layout');
    if (!topDockLayout) return;

    const activeTabBtns = Array.from(
      topDockLayout.querySelectorAll('.dock-tab.dock-tab-active .dock-tab-btn')
    ).filter(tab => tab.closest('.dock-layout') === topDockLayout);
    // When the workspace is split into several tab-sets, use the one holding
    // the keyboard focus rather than whichever comes first.
    const focusedPanel = self._focusedPanel(topDockLayout);
    const notExplorer = tab => !tab.id.includes('id-object-explorer');
    const activeTabBtn =
      activeTabBtns.find(tab => notExplorer(tab) &&
        tab.closest('.dock-panel') === focusedPanel) ||
      activeTabBtns.find(notExplorer) ||
      activeTabBtns[0];
    if (!activeTabBtn) return;

    // Restrict navigation to the tabs of the same tab-set (dock panel) as the
    // active tab, so cycling stays within the workspace tabs and does not
    // include the object explorer or a tool's nested tabs.
    const panel = activeTabBtn.closest('.dock-panel');
    const dockLayoutTabs = panel ? Array.from(
      panel.querySelectorAll('.dock-tab-btn'))
      .filter(tab => tab.closest('.dock-panel') === panel &&
        tab.closest('.dock-layout') === topDockLayout) : [];

    // Cycling needs a second tab to move to, but the last tab can be closed.
    const minTabs = combo.key === shortcutObj.close_tab_panel ? 1 : 2;
    if (dockLayoutTabs.length >= minTabs) {
      const activeTabIndex = dockLayoutTabs.indexOf(activeTabBtn);
      self._focusTab(dockLayoutTabs, activeTabIndex, shortcutObj, combo);
    }
  },
  // The tab-set (dock panel) of topDockLayout that holds the keyboard focus,
  // or null when the focus is elsewhere.
  _focusedPanel: function(topDockLayout) {
    let elem = document.activeElement;
    // Tool iframes are rendered in #layout-portal, outside the dock layout,
    // and laid over a placeholder in their panel that names them in
    // data-target, so find the panel through that placeholder.
    if (elem?.tagName === 'IFRAME' && elem.id) {
      elem = Array.from(topDockLayout.querySelectorAll('[data-target]'))
        .find(el => el.dataset.target === elem.id) ?? elem;
    }
    // Step out of any tool's own nested dock layout to the workspace panel.
    let panel = elem?.closest?.('.dock-panel');
    while (panel && panel.closest('.dock-layout') !== topDockLayout) {
      panel = panel.parentElement?.closest('.dock-panel');
    }
    return panel ?? null;
  },
  // The layout docker of the workspace being shown. In the classic layout
  // currentWorkspace stays at the default, and every workspace docker points
  // at the default one anyway.
  _currentWorkspaceDocker: function() {
    const docker = pgAdmin.Browser.docker;
    return docker?.[docker?.currentWorkspace] ?? docker?.default_workspace;
  },
  _focusTab: function(dockLayoutTabs, activeTabIdx, shortcut_obj, combo){
    if(combo.key === shortcut_obj.close_tab_panel) {
      // rc-tabs gives each tab button the id `rc-tabs-<n>-tab-<panel id>`,
      // where <n> is a counter that soon runs past one digit.
      const panelId = dockLayoutTabs[activeTabIdx].id
        ?.replace(/^rc-tabs-[^-]+-tab-/, '');
      if (panelId) {
        this._currentWorkspaceDocker()?.close(panelId);
      }
    } else {
      if (combo.key === shortcut_obj.tabbed_panel_backward) activeTabIdx = (activeTabIdx + dockLayoutTabs.length - 1) % dockLayoutTabs.length;
      else if (combo.key === shortcut_obj.tabbed_panel_forward) activeTabIdx = (activeTabIdx + 1) % dockLayoutTabs.length;
      dockLayoutTabs[activeTabIdx]?.click();
      dockLayoutTabs[activeTabIdx]?.focus();
    }
  },
  bindLeftTree: function() {
    const tree = this.getTreeDetails();

    // The Object Explorer can be collapsed, and focus() on a hidden element
    // does nothing at all, so ask for it to be shown first. Focus is deferred
    // to give React a chance to paint the panel before we move into it.
    pgAdmin.Browser.Events.trigger(SHOW_OBJECT_EXPLORER_EVENT);
    setTimeout(()=>{
      const panel = document.querySelector('[id="id-object-explorer"]');
      // Focus the tree rather than the panel around it. The panel is a plain
      // div with no tabindex, so focusing it has never done anything; the
      // tree carries tabindex="-1" and can actually take focus, which is
      // what makes the arrow keys work once the shortcut has been pressed.
      // There is deliberately no fallback to the panel: it cannot take focus,
      // and giving it a tabindex purely to catch this case would land the
      // keyboard on a container that handles no keys, which is worse for
      // anyone navigating by keyboard than leaving focus where it was.
      panel?.querySelector('.file-tree')?.focus();
      tree.t.select(tree.i);
    }, 0);
  },
  bindToggleObjectExplorer: function() {
    // The provider owns the visibility state; it listens for this.
    pgAdmin.Browser.Events.trigger(TOGGLE_OBJECT_EXPLORER_EVENT);
  },
  bindSubMenuQueryTool: function() {
    const tree = this.getTreeDetails();

    if (!tree.d)
      return;

    // Check if the query tool is enabled for the current node
    let disabled = pgBrowser.MainMenus.find((m)=>(m.name=='tools'))?.menuItems?.find((m)=>(m.name=='query_tool'))?.isDisabled;
    // Call data grid method to render query tool
    !disabled && pgAdmin.Tools.SQLEditor.showQueryTool('', tree.i);
  },
  bindSubMenuViewData: function() {
    const tree = this.getTreeDetails();

    if (!tree.d)
      return;

    // Call data grid method to render view data
    // 1, 2 are used for limit
    pgAdmin.Tools.SQLEditor.showViewData({'mnuid': 3}, tree.i);
  },
  bindSubMenuSearchObjects: function() {
    const tree = this.getTreeDetails();

    if (!tree.d)
      return;

    // Check if the search objects is enabled for the current node
    let disabled = pgBrowser.MainMenus.find((m)=>(m.name=='tools'))?.menuItems?.find((m)=>(m.name=='search_objects'))?.isDisabled;
    // Call show search object to open the search object dialog.
    !disabled && pgAdmin.Tools.SearchObjects.show_search_objects('', tree.i);
  },
  bindSubMenuProperties: function() {
    const tree = this.getTreeDetails();

    if (!tree.d || pgAdmin.Browser.Nodes[tree.t.itemData(tree.i)._type].collection_node === true)
      return;

    // Open properties dialog in edit mode
    pgAdmin.Browser.Node.callbacks.show_obj_properties.call(
      pgAdmin.Browser.Nodes[tree.t.itemData(tree.i)._type], {action: 'edit'}
    );
  },
  bindSubMenuCreate: function() {
    const tree = this.getTreeDetails();
    let node_obj = pgAdmin.Browser.Nodes[tree.t.itemData(tree.i)._type];
    if (!tree.d){
      return;
    } else if(node_obj.collection_node === true) {
      const menuItems = pgAdmin.Browser.all_menus_cache.context?.[node_obj.type];
      // Filter all items with category 'create'.
      const createMenuItems = Object.values(menuItems || {}).filter(
        item => item.category === 'create'
      );
      // If more than 1 create menu, ignore shortcut.
      if(createMenuItems.length > 1) return;

      if(node_obj.node) {
        node_obj = pgAdmin.Browser.Nodes[node_obj.node];
      } else {
        return;
      }
    }

    // Open properties dialog in edit mode
    pgAdmin.Browser.Node.callbacks.show_obj_properties.call(
      node_obj, {action: 'create', item: tree.i}
    );
  },
  bindSubMenuDelete: function(event) {
    const tree = this.getTreeDetails();
    if (!tree.d || pgAdmin.Browser.Nodes[tree.t.itemData(tree.i)._type].collection_node === true || !event?.target?.classList?.contains('file-tree'))
      return;

    // Call delete object callback
    pgAdmin.Browser.Node.callbacks.delete_obj.call(pgAdmin.Browser.Nodes[tree.t.itemData(tree.i)._type]);
  },
  bindSubMenuRefresh: function(event) {
    event?.preventDefault();
    const tree = pgBrowser.keyboardNavigation.getTreeDetails();

    // Call refresh object callback
    pgAdmin.Browser.Node.callbacks.refresh.call(pgAdmin.Browser.Nodes[tree.t.itemData(tree.i)._type]);
  },
  bindDirectDebugging: function() {
    const tree = this.getTreeDetails();
    const type = tree.t.itemData(tree.i)._type;

    if (!tree.d || (type !== 'function' && type !== 'procedure'))
      return;

    if (pgAdmin.Tools.Debugger.canDebug(tree.d, tree.i, {'debug_type': 'direct'})) {
      // Call debugger callback
      pgAdmin.Tools.Debugger.getFunctionInformation(pgAdmin.Browser.Nodes[type]);
    }
  },
  isPropertyPanelVisible: function() {
    let isPanelVisible = false;
    _.each(pgAdmin.Browser.docker.default_workspace.findPanels(), (panel) => {
      if (panel._type === 'properties')
        isPanelVisible = panel.isVisible();
    });
    return isPanelVisible;
  },
  getTreeDetails: function() {
    const tree = pgAdmin.Browser.tree;
    const selectedTreeNode = tree.selected() ? tree.selected() : tree.first();
    const selectedTreeNodeData = selectedTreeNode ? tree.itemData(selectedTreeNode) : undefined;

    return {
      t: tree,
      i: selectedTreeNode,
      d: selectedTreeNodeData,
    };
  },
  bindOpenQuickSearch: function() {
    pgWindow.pgAdmin.Browser.all_menus_cache.help.mnu_quick_search_help.callback();
  },
  bindAddGridRow: function() {
    let gridElem = document.activeElement.closest('.pgrt')?.parentElement;
    if (gridElem) {
      gridElem.querySelector('button[data-test="add-row"]')?.click();
    }
  }
});

module.exports = pgAdmin.Browser.keyboardNavigation;
