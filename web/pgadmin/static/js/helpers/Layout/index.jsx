/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import React, { useRef, useMemo, useEffect, useCallback, useState } from 'react';
import DockLayout from 'rc-dock';
import PropTypes from 'prop-types';
import EventBus from '../EventBus';
import getApiInstance from '../../api_instance';
import url_for from 'sources/url_for';
import { PgIconButton } from '../../components/Buttons';
import CloseIcon from '@mui/icons-material/CloseRounded';
import gettext from 'sources/gettext';
import {ExpandDialogIcon, MinimizeDialogIcon } from '../../components/ExternalIcon';
import { Box } from '@mui/material';
import ErrorBoundary from '../ErrorBoundary';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';
import ContextMenu from '../../components/ContextMenu';
import { showRenameTab } from '../../Dialogs';
import usePreferences from '../../../../preferences/static/js/store';
import _ from 'lodash';
import UtilityView from '../../UtilityView';
import ToolView, { getToolTabParams } from '../../ToolView';
import { ApplicationStateProvider, useApplicationState } from '../../../../settings/static/ApplicationStateProvider';
import { BROWSER_PANELS, WORKSPACES } from '../../../../browser/static/js/constants';
import pgWindow from 'sources/window';
import { registerMainWindowListener } from '../../utils';

export function TabTitle({id, closable, defaultInternal}) {
  const layoutDocker = React.useContext(LayoutDockerContext);
  const internal = layoutDocker?.find(id)?.internal ?? defaultInternal;
  const showServerColorIndicator = usePreferences(
    (state) => state.getPreferencesForModule('browser')?.show_server_color_indicator ?? false
  );
  const [attrs, setAttrs] = useState({
    icon: internal.icon,
    title: internal.title,
    tooltip: internal.tooltip ?? internal.title,
    bgcolor: internal.bgcolor,
    fgcolor: internal.fgcolor,
  });
  // Track visibility state to trigger re-renders when tabs switch
  const [isVisible, setIsVisible] = useState(layoutDocker?.isTabVisible(id) ?? false);

  const onContextMenu = useCallback((e)=>{
    const g = layoutDocker.find(id)?.group??'';
    if((layoutDocker.noContextGroups??[]).includes(g)) return;

    e.preventDefault();
    layoutDocker.eventBus.fireEvent(LAYOUT_EVENTS.CONTEXT, e, id);
  }, []);

  const onMouseDown = useCallback((e)=>{
    if(closable && e.button === 1) {
      e.preventDefault();
      layoutDocker.close(id);
    }
  }, [closable, id, layoutDocker]);

  useEffect(()=>{
    // Initialize visibility immediately once the effect runs and layoutObj is available
    setIsVisible(layoutDocker?.isTabVisible(id) ?? false);

    const deregister = layoutDocker.eventBus.registerListener(LAYOUT_EVENTS.REFRESH_TITLE, (panelId)=>{
      if(panelId == id) {
        const internal = layoutDocker?.find(id)?.internal??{};
        setAttrs({
          icon: internal.icon,
          title: internal.title,
          tooltip: internal.tooltip ?? internal.title,
          bgcolor: internal.bgcolor,
          fgcolor: internal.fgcolor,
        });
        layoutDocker.saveLayout();
      }
    });

    // Listen for tab activation to update visibility state
    // This ensures the color indicator appears/disappears when switching tabs
    const activeListener = layoutDocker.eventBus.registerListener(LAYOUT_EVENTS.ACTIVE, () => {
      const visible = layoutDocker?.isTabVisible(id);
      setIsVisible(visible);
    });

    // Listen for server color updates
    // This custom event is triggered specifically when server bgcolor/fgcolor changes
    const serverColorsUpdatedHandler = (serverId, colorData) => {
      const panelData = layoutDocker?.find(id);
      if (!panelData?.internal) {
        return;
      }

      const tabServerId = panelData.internal.server_id;
      if (!tabServerId || tabServerId !== serverId) {
        return;
      }

      // Update internal data and attrs with new colors
      panelData.internal.bgcolor = colorData.bgcolor || null;
      panelData.internal.fgcolor = colorData.fgcolor || null;
      if (panelData.metaData?.tabParams) {
        panelData.metaData.tabParams.bgcolor = colorData.bgcolor || null;
        panelData.metaData.tabParams.fgcolor = colorData.fgcolor || null;
      }
      setAttrs(prev => ({
        ...prev,
        bgcolor: colorData.bgcolor || null,
        fgcolor: colorData.fgcolor || null,
      }));
      // Persist the updated colors so they survive reloads
      layoutDocker.saveLayout();
    };

    // Listen to the custom server color update event
    const mainEvents = pgWindow.pgAdmin?.Browser?.Events;
    const deregisterColors = mainEvents &&
      registerMainWindowListener(mainEvents, 'pgadmin:server:colors:updated', serverColorsUpdatedHandler);

    return ()=>{
      deregister?.();
      activeListener?.();
      deregisterColors?.();
    };
  }, []);

  return (
    <Box
      title={attrs.tooltip}
      onContextMenu={onContextMenu}
      onMouseDown={onMouseDown}
      sx={{
        display: 'flex',
        alignItems: 'center',
        width: '100%'
      }}>
      {attrs.icon && <span className={`dock-tab-icon ${attrs.icon}`}></span>}
      {showServerColorIndicator && attrs.bgcolor && !isVisible && (
        <Box
          component="span"
          sx={{
            width: '12px',
            height: '12px',
            borderRadius: '50%',
            backgroundColor: attrs.bgcolor,
            marginLeft: '2px',
            marginRight: '4px',
            flexShrink: 0,
            border: '1px solid rgba(0, 0, 0, 0.1)',
          }}
        />
      )}
      <span style={{textOverflow: 'ellipsis', overflow: 'hidden', whiteSpace: 'nowrap'}} data-visible={isVisible}>{attrs.title}</span>
      {closable && <PgIconButton title={gettext('Close')} icon={<CloseIcon style={{height: '0.7em'}} />} size="xs" noBorder onClick={()=>{
        layoutDocker.close(id);
      }} style={{margin: '-1px -10px -1px 0'}} />}
    </Box>
  );
}

TabTitle.propTypes = {
  id: PropTypes.string,
  closable: PropTypes.bool,
  defaultInternal: PropTypes.object
};

export class LayoutDocker {
  constructor(layoutId, defaultLayout, resetToTabPanel, noContextGroups) {
    this.layoutId = layoutId;
    this.defaultLayout = defaultLayout;
    /* When reset layout, we'll move the manually added tabs to this panel */
    this.resetToTabPanel = resetToTabPanel;
    // don't show context for these groups
    this.noContextGroups = noContextGroups??[];
    this.noContextGroups.push('dialogs');

    this.layoutObj = null;
    this.eventBus = new EventBus();
  }

  close(panelId, force=false) {
    const panelData = this.find(panelId);
    if(!panelData) {
      return;
    }
    if(!panelData.internal?.closable) {
      return;
    }
    if(panelData.internal?.manualClose && !force) {
      // One tab from the open batch is already the one being asked.
      // Any other close is a single tab: show its dialog, but do not
      // take over the batch. A user close of the batch head must be
      // able to re-prompt: asked only guards the batch's own scheduled
      // fire, otherwise a missed cancel path bricks the tab's X.
      const inBatch = this._closeBatch?.head === panelId;
      if(inBatch) {
        this._closeBatch.asked = null;
      }
      this._askToClose(panelId, inBatch);
    } else {
      // When the active tab is closed, rc-dock selects the tab to its right,
      // or the first tab if there is none. Match browser behaviour instead,
      // selecting the tab to the right or, failing that, the one to the left.
      // The neighbour is activated before removal so that rc-dock leaves the
      // selection alone and the saved layout records the right active tab.
      // Closing the tab a batch is asking about moves to the next one in
      // that batch instead.
      const parentTabs = panelData.parent?.tabs ?? [];
      const closedIdx = parentTabs.indexOf(panelData);
      const wasBatchHead = this._closeBatch?.head === panelId;
      const nextInBatch = wasBatchHead ? this._nextBatchId(panelId) : null;
      if(nextInBatch) {
        this.focus(nextInBatch);
      } else if(closedIdx >= 0 && panelData.parent.activeId == panelData.id) {
        const nextTab = parentTabs[closedIdx + 1] ?? parentTabs[closedIdx - 1];
        if(nextTab) {
          this.focus(nextTab.id);
        }
      }
      this.layoutObj.dockMove(this.find(panelId) ?? panelData, null, 'remove');
      if(this._closeBatch) {
        this._closeBatch.ids = this._closeBatch.ids.filter((id)=>id !== panelId && this.find(id));
        if(wasBatchHead) {
          if(this._closeBatch.ids.length) {
            this._presentNextInBatch();
            return;
          }
          this._closeBatch = null;
        }
      }
      // rc-dock is not firing the "active" event after a tab is removed
      // and another is focussed. here we try get the new active id and
      // manually fire the active event
      const newActiveId = this.find(panelData?.parent?.id)?.activeId;
      if(newActiveId) {
        this.eventBus.fireEvent(LAYOUT_EVENTS.ACTIVE, newActiveId);
      }
    }
  }

  // A tab id resolves to its group; a group id is returned as itself.
  getParentWithTabs(panelId) {
    let parentData = this.find(panelId);
    if(!parentData) {
      return null;
    }
    if(_.isUndefined(parentData.tabs)) {
      parentData = parentData.parent;
    }
    return parentData?.tabs ? parentData : null;
  }

  getClosableTabsToTheRight(panelId) {
    const parentData = this.getParentWithTabs(panelId);
    if(!parentData) {
      return [];
    }
    const idx = parentData.tabs.findIndex((t)=>t.id == panelId);
    if(idx < 0) {
      return [];
    }
    // slice() copies the tail: close() removes tabs and would shift the list.
    return parentData.tabs.slice(idx + 1).filter((t)=>t.internal?.closable);
  }

  closeAll(panelId, exceptCurrent=false) {
    const tabs = this.getParentWithTabs(panelId)?.tabs ?? [];
    this.closeTabs(tabs.filter((t)=>t.internal?.closable && (exceptCurrent ? t.id != panelId : true)));
  }

  closeToTheRight(panelId) {
    this.closeTabs(this.getClosableTabsToTheRight(panelId));
  }

  // Tabs that close by themselves go immediately. Tabs that decide for
  // themselves are asked one at a time, right to left, and only after the
  // tab is on screen, so the save dialog is not opened in a hidden iframe.
  // A new batch replaces one that is still in progress.
  closeTabs(tabs) {
    if(!tabs?.length) {
      return;
    }
    const token = (this._batchToken = (this._batchToken || 0) + 1);
    this._closeBatch = null;
    const manualIds = [];
    const immediateIds = [];
    tabs.forEach((t)=>{
      if(t.internal?.manualClose) {
        manualIds.push(t.id);
      } else {
        immediateIds.push(t.id);
      }
    });
    immediateIds.forEach((id)=>this.close(id));
    const ids = manualIds.filter((id)=>this.find(id));
    if(!ids.length) {
      return;
    }
    this._closeBatch = {token, ids, head: null, asked: null};
    this._presentNextInBatch();
  }

  // The user kept this tab. Leave it open and ask the next one.
  // Cancelling a single tab, outside a batch, only dismisses its dialog.
  retainTabInCloseQueue(panelId) {
    const batch = this._closeBatch;
    if(!batch?.ids.includes(panelId)) {
      return;
    }
    const wasHead = batch.head === panelId;
    batch.ids = batch.ids.filter((id)=>id !== panelId);
    batch.asked = null;
    if(wasHead) {
      this._presentNextInBatch();
    }
  }

  _nextBatchId(excludingId) {
    const ids = this._closeBatch?.ids;
    if(!ids) {
      return null;
    }
    for(let i = ids.length - 1; i >= 0; i--) {
      if(ids[i] !== excludingId && this.find(ids[i])) {
        return ids[i];
      }
    }
    return null;
  }

  _presentNextInBatch() {
    const batch = this._closeBatch;
    if(!batch) {
      return;
    }
    batch.ids = batch.ids.filter((id)=>this.find(id));
    if(!batch.ids.length) {
      this._closeBatch = null;
      return;
    }
    batch.head = batch.ids[batch.ids.length - 1];
    batch.asked = null;
    this._askToClose(batch.head, true);
  }

  // inBatch waits until the tab has been painted, because its iframe is
  // display:none until then. A single close of the already visible tab
  // asks immediately.
  _askToClose(panelId, inBatch=false) {
    if(!this.find(panelId)) {
      return;
    }
    const token = this._closeBatch?.token;
    const alreadyVisible = this.isTabVisible(panelId);
    if(!alreadyVisible) {
      this.focus(panelId);
    }
    // close() focuses the next batch tab before removal, so it is already
    // visible here. The tool still needs the active event to treat itself
    // as on screen.
    if(!alreadyVisible || inBatch) {
      this.eventBus.fireEvent(LAYOUT_EVENTS.ACTIVE, panelId);
    }
    const fire = ()=>{
      if(!this.find(panelId)) {
        return;
      }
      if(inBatch) {
        const batch = this._closeBatch;
        if(!batch || batch.token !== token || batch.head !== panelId || batch.asked === panelId) {
          return;
        }
        batch.asked = panelId;
      }
      this.eventBus.fireEvent(LAYOUT_EVENTS.CLOSING, panelId);
    };
    if(inBatch || !alreadyVisible) {
      requestAnimationFrame(()=>requestAnimationFrame(fire));
    } else {
      fire();
    }
  }

  focus(panelId) {
    this.layoutObj.updateTab(panelId, null, true);
  }

  //it will navigate to nearest panel/tab
  navigatePanel() {
    this.layoutObj.navigateToPanel();
  }

  find(...args) {
    return this.layoutObj?.find(...args);
  }

  setTitle(panelId, title, icon, tooltip) {
    const panelData = this.find(panelId);
    if(!panelData) return;

    const internal = {
      ...panelData.internal,
    };
    if(title) {
      internal.title = title;
    }
    if(icon) {
      internal.icon = icon;
    }
    if(tooltip) {
      internal.tooltip = tooltip;
    }
    panelData.internal = internal;
    this.eventBus.fireEvent(LAYOUT_EVENTS.REFRESH_TITLE, panelId);
  }

  setInternalAttrs(panelId, attrs) {
    const panelData = this.find(panelId);
    panelData.internal = {
      ...panelData.internal,
      ...attrs,
    };
  }

  getInternalAttrs(panelId) {
    const panelData = this.find(panelId);
    return panelData.internal;
  }

  openDialog(panelData, width=500, height=300) {
    let panel = this.layoutObj.find(panelData.id);
    if(panel) {
      this.layoutObj.dockMove(panel, null, 'front');
    } else {
      let {width: lw, height: lh} = this.layoutObj.getLayoutSize();
      /* position in more top direction */
      lw = (lw - width)/2;
      lh = (lh - height)/5;
      this.layoutObj.dockMove({
        x: lw,
        y: lh,
        w: width,
        h: height,
        tabs: [LayoutDocker.getPanel({
          ...panelData,
          content: <ErrorBoundary>{panelData.content}</ErrorBoundary>,
          group: 'dialogs',
          closable: true,
        })],
      }, null, 'float');
    }
  }

  isTabOpen(panelId) {
    return Boolean(this.layoutObj?.find(panelId));
  }

  isTabVisible(panelId) {
    let panelData = this.layoutObj?.find(panelId);
    return panelData?.parent?.activeId == panelData?.id;
  }

  openTab(panelData, refTabId, direction='middle', forceRerender=false) {
    let panel = this.layoutObj.find(panelData.id);
    if(panel) {
      const alreadyVisible = this.isTabVisible(panelData.id);
      if(forceRerender) {
        this.layoutObj.updateTab(panelData.id, LayoutDocker.getPanel(panelData), true);
      } else {
        this.focus(panelData.id);
      }
      // rc-dock is not firing the "active" event for this either
      if(!alreadyVisible) {
        this.eventBus.fireEvent(LAYOUT_EVENTS.ACTIVE, panelData.id);
      }
    } else {
      let tgtPanel = this.layoutObj.find(refTabId);
      this.layoutObj.dockMove(LayoutDocker.getPanel(panelData), tgtPanel, direction);
    }
  }

  loadLayout(savedLayout) {
    if (!savedLayout) {
      // No saved layout - DockLayout already initialized with defaultLayout
      return;
    }
    try {
      this.layoutObj.loadLayout(JSON.parse(savedLayout));
      this.addMissingDefaultPanels();
    } catch {
      /* Fallback to default */
      this.layoutObj.loadLayout(this.defaultLayout);
    }
  }

  addMissingDefaultPanels() {
    // Flatten both layouts to get all tabs
    const flattenLayout = (box, arr) => {
      box.children.forEach((child) => {
        if (child.children) {
          flattenLayout(child, arr);
        } else {
          arr.push(...(child.tabs ?? []));
        }
      });
    };

    const flatDefault = [];
    const flatCurrent = [];
    flattenLayout(this.defaultLayout.dockbox, flatDefault);
    flattenLayout(this.layoutObj.getLayout().dockbox, flatCurrent);

    // Find tabs in default but not in saved layout
    const missingTabs = _.differenceBy(flatDefault, flatCurrent, 'id');

    // Only add non-closable tabs (closable tabs may have been intentionally removed)
    const missingNonClosableTabs = missingTabs.filter(tab => !tab.internal?.closable);

    if (missingNonClosableTabs.length === 0) return;

    // Save the active tab IDs for each panel group before adding missing tabs,
    // so that newly added tabs don't steal focus from the user's current tab.
    const savedActiveIds = [];
    const collectActiveIds = (box) => {
      box.children.forEach((child) => {
        if (child.children) {
          collectActiveIds(child);
        } else if (child.activeId) {
          savedActiveIds.push(child.activeId);
        }
      });
    };
    collectActiveIds(this.layoutObj.getLayout().dockbox);

    // Add each missing tab next to a sibling from its original panel group,
    // keeping the position it has in the default layout.
    missingNonClosableTabs.forEach((tab) => {
      const sibling = this.findSiblingPlacement(tab.id, (id) => flatCurrent.some(t => t.id === id));
      if (sibling) {
        this.openTab({
          id: tab.id,
          content: tab.content,
          ...tab.internal
        }, sibling.id, sibling.direction);
      } else if (this.resetToTabPanel) {
        // Fallback: add to the reset panel location
        this.openTab({
          id: tab.id,
          content: tab.content,
          ...tab.internal
        }, this.resetToTabPanel, 'middle');
      }
      // Track restored tabs so subsequent missing tabs can dock next to them
      // instead of a stale sibling.
      flatCurrent.push({id: tab.id});
    });

    // Restore the original active tabs so newly added tabs don't steal focus
    savedActiveIds.forEach((activeId) => {
      this.focus(activeId);
    });
  }

  /**
   * Finds an open tab that shares a panel group with the given tab in the
   * default layout.
   * @param {string} tabId - id of the tab to find a sibling for.
   * @param {function} isOpen - predicate telling whether a tab id is open.
   * @returns {string|undefined} id of the open sibling, if any.
   */
  findSiblingTab(tabId, isOpen) {
    const siblingIds = this.findDefaultTab(tabId)?.panel.tabs.map(t => t.id);
    return siblingIds?.find(id => id !== tabId && isOpen(id));
  }

  /**
   * Finds the open sibling and dock direction needed to restore a default
   * tab at its original position within its panel group.
   * @param {string} tabId - id of the tab to place.
   * @param {function} isOpen - predicate telling whether a tab id is open.
   * @returns {{id: string, direction: string}|null}
   */
  findSiblingPlacement(tabId, isOpen) {
    const siblingIds = this.findDefaultTab(tabId)?.panel.tabs.map(t => t.id);
    if (!siblingIds) return null;

    const tabIdx = siblingIds.indexOf(tabId);

    // Prefer the nearest preceding sibling from the default layout and insert
    // after it, so the added tab keeps its default position instead of
    // landing before the sibling (e.g. first in the panel).
    for (let i = tabIdx - 1; i >= 0; i--) {
      if (isOpen(siblingIds[i])) {
        return {id: siblingIds[i], direction: 'after-tab'};
      }
    }

    // No preceding sibling in the current layout: insert before the nearest
    // following sibling that exists.
    for (let i = tabIdx + 1; i < siblingIds.length; i++) {
      if (isOpen(siblingIds[i])) {
        return {id: siblingIds[i], direction: 'middle'};
      }
    }
    return null;
  }

  /**
   * Finds a tab in the default layout along with its holding panel and parent box.
   * @param {string} tabId - id of the tab to look for.
   * @returns {{tab: object, panel: object, parent: object}|null}
   */
  findDefaultTab(tabId) {
    const search = (box) => {
      for (const child of box?.children ?? []) {
        if (child.children) {
          const result = search(child);
          if (result) return result;
        } else {
          const tab = child.tabs?.find(t => t.id === tabId);
          if (tab) return {tab, panel: child, parent: box};
        }
      }
      return null;
    };
    return search(this.defaultLayout?.dockbox);
  }

  /**
   * Works out where a closed default tab should be docked: next to an open
   * tab of its original panel group, or else beside the neighbouring panel
   * it sat next to in the default layout.
   * @param {string} tabId - id of the closed tab.
   * @returns {{refTabId: string, direction: string}|null} an open tab to dock
   * against and the rc-dock direction, or null when nothing relevant is open.
   */
  findDefaultDockPosition(tabId) {
    const isOpen = (id) => this.isTabOpen(id);
    const siblingId = this.findSiblingTab(tabId, isOpen);
    if (siblingId) {
      return {refTabId: siblingId, direction: 'middle'};
    }

    const collectIds = (box) => [
      ...(box.tabs?.map(t => t.id) ?? []),
      ...(box.children ?? []).flatMap(collectIds),
    ];
    const findAdjacent = (box) => {
      const children = box?.children ?? [];
      for (let i = 0; i < children.length; i++) {
        const child = children[i];
        if (child.tabs?.some(t => t.id === tabId)) {
          for (const adjIdx of [i - 1, i + 1]) {
            const openId = collectIds(children[adjIdx] ?? {}).find(isOpen);
            if (openId) {
              const isAfter = i > adjIdx;
              const direction = box.mode === 'vertical'
                ? (isAfter ? 'bottom' : 'top')
                : (isAfter ? 'right' : 'left');
              return {refTabId: openId, direction};
            }
          }
        } else if (child.children) {
          const res = findAdjacent(child);
          if (res) return res;
        }
      }
      return null;
    };
    return findAdjacent(this.defaultLayout?.dockbox);
  }

  /**
   * Re-opens a closed default tab where it originally was, keeping the size
   * and other properties of the panel that held it.
   * @param {string} tabId - id of the default tab to re-open.
   * @param {string} fallbackTabId - tab whose panel is used when the original
   * position can't be worked out.
   */
  reopenDefaultTab(tabId, fallbackTabId) {
    const defaultTab = this.findDefaultTab(tabId);
    if (!defaultTab || this.isTabOpen(tabId)) return;

    const {tab, panel, parent: defaultParent} = defaultTab;
    const newTab = LayoutDocker.getPanel({id: tab.id, content: tab.content, ...tab.internal});
    const dockPos = this.findDefaultDockPosition(tabId);
    const target = this.find(dockPos?.refTabId ?? fallbackTabId);
    const refPanel = target && ('tabs' in target ? target : target.parent);
    if (!refPanel) return;

    // Side directions need a panel target in a linear box, and can't split
    // maximised/floating/windowed panels; other cases join the target's group.
    if (!['left', 'right', 'top', 'bottom'].includes(dockPos?.direction)
      || !['horizontal', 'vertical'].includes(refPanel.parent?.mode)) {
      this.layoutObj.dockMove(newTab, refPanel, 'middle');
      return;
    }

    const dockMode = ['left', 'right'].includes(dockPos.direction) ? 'horizontal' : 'vertical';
    const wasSameAxis = refPanel.parent?.mode === dockMode;
    const defaultRefTab = this.findDefaultTab(dockPos.refTabId);
    const defaultRefSize = (
      defaultRefTab?.parent === defaultParent
      && typeof defaultRefTab.panel.size === 'number'
      && defaultRefTab.panel.size >= 0
    ) ? defaultRefTab.panel.size : 200;
    const hasChangeLayout = typeof this.layoutObj.changeLayout === 'function';

    if (hasChangeLayout) {
      this._suppressLayoutChange = true;
    }
    try {
      this.layoutObj.dockMove({
        ..._.pick(panel, ['size', 'minWidth', 'minHeight', 'maxWidth', 'maxHeight', 'maximizable']),
        tabs: [newTab],
      }, refPanel, dockPos.direction);
    } finally {
      this._suppressLayoutChange = false;
    }

    // rc-dock's dockPanelToPanel resets both panels to 200 on perpendicular
    // splits (or copies refPanel.size on same-axis splits), so restore the
    // default sizes afterwards and emit a single layout change with them.
    const reopenedPanel = this.find(tab.id)?.parent;
    const updatedRefPanel = this.find(dockPos.refTabId)?.parent;
    if (reopenedPanel && typeof panel.size === 'number' && panel.size >= 0) {
      reopenedPanel.size = panel.size;
    }
    if (!wasSameAxis && updatedRefPanel) {
      updatedRefPanel.size = defaultRefSize;
    }
    if (hasChangeLayout) {
      this.layoutObj.changeLayout(this.layoutObj.getLayout(), tab.id, dockPos.direction);
    }
  }

  saveLayout(l) {
    let api = getApiInstance();
    if(!this.layoutId || !this.layoutObj) {
      return;
    }
    const formData = new FormData();
    formData.append('setting', this.layoutId);
    formData.append('value', JSON.stringify(l || this.layoutObj.saveLayout()));
    api.post(url_for('settings.store_bulk'), formData)
      .catch(()=>{/* No need to throw error */});
  }

  resetLayout() {
    const flatCurr = [];
    const flatDefault = [];

    // flatten the nested tabs into an array
    const flattenLayout = (box, arr)=>{
      box.children.forEach((child)=>{
        if(child.children) {
          flattenLayout(child, arr);
        } else {
          arr.push(...(child.tabs ?? []));
        }
      });
    };

    flattenLayout(this.defaultLayout.dockbox, flatDefault);
    flattenLayout(this.layoutObj.getLayout().dockbox, flatCurr);

    // Find the difference between default layout and current layout
    let saveNonDefaultTabs = _.differenceBy(flatCurr, flatDefault, 'id');

    // load the default layout
    this.layoutObj.loadLayout(this.defaultLayout);
    const focusOn = this.find(this.resetToTabPanel)?.activeId;

    // Restore the tabs that were open. The metaData must be carried over,
    // as saveTab() needs it to persist the tab for the application state
    // restore on the next load, and so must the group, or the tab falls
    // back to the 'default' group until the page is reloaded.
    saveNonDefaultTabs.forEach((t)=>{
      this.openTab({
        id: t.id, content: t.content, metaData: t.metaData,
        ...(t.group ? {group: t.group} : {}),
        ...t.internal
      }, this.resetToTabPanel, 'middle');
    });

    focusOn && this.focus(focusOn);
    this.saveLayout();
    // Anything that tracks state alongside the layout, e.g. whether the
    // Object Explorer is collapsed, needs to know the layout went back to
    // its defaults.
    this.eventBus.fireEvent(LAYOUT_EVENTS.RESET);
  }

  static getPanel({icon, title, closable, tooltip, renamable, manualClose, bgcolor, fgcolor, server_id, ...attrs}) {
    const internal = {
      icon: icon,
      title: title,
      tooltip: tooltip,
      closable: _.isUndefined(closable) ? manualClose : closable,
      renamable: renamable,
      manualClose: manualClose,
      bgcolor: bgcolor,
      fgcolor: fgcolor,
      server_id: server_id, // Store server_id to enable color updates when server properties change
    };

    return {
      cached: true,
      group: 'default',
      minWidth: 200,
      ...attrs,
      closable: false,
      title: <TabTitle id={attrs.id} closable={attrs.group!='dialogs' && closable} defaultInternal={internal}/>,
      internal: internal
    };
  }

  static moveTo(direction) {
    let dockBar = document.activeElement.closest('.dock')?.querySelector('.dock-bar.drag-initiator');
    if(dockBar) {
      let key = {
        key: 'ArrowRight', keyCode: 39, which: 39, code: 'ArrowRight',
        metaKey: false, ctrlKey: false, shiftKey: false, altKey: false,
        bubbles: true,
      };
      if(direction == 'right') {
        key = {
          ...key,
          key: 'ArrowRight', keyCode: 39, which: 39, code: 'ArrowRight'
        };
      } else if(direction == 'left') {
        key = {
          ...key,
          key: 'ArrowLeft', keyCode: 37, which: 37, code: 'ArrowLeft',
        };
      }
      dockBar.dispatchEvent(new KeyboardEvent('keydown', key));
    }
  }

  static switchPanel() {
    let currDockPanel = document.activeElement.closest('.dock-panel.dock-style-default');
    let dockLayoutPanels = currDockPanel?.closest('.dock-layout').querySelectorAll('.dock-panel.dock-style-default');
    if(dockLayoutPanels?.length > 1) {
      for(let i=0; i<dockLayoutPanels.length; i++) {
        if(dockLayoutPanels[i] == currDockPanel) {
          let newPanelIdx = (i+1)%dockLayoutPanels.length;
          dockLayoutPanels[newPanelIdx]?.querySelector('.dock-tab.dock-tab-active .dock-tab-btn')?.focus();
          break;
        }
      }
    }
  }
}

export const LayoutDockerContext = React.createContext(new LayoutDocker(null, null));

function DialogClose({panelData}) {
  const layoutDocker = React.useContext(LayoutDockerContext);
  // In a dialog, panelData is the data of the container panel and not the
  // data of actual dialog tab. panelData.activeId gives the id of dialog tab.
  return (
    <Box
      sx={{
        display: 'flex',
        alignItems: 'center'
      }}>
      <PgIconButton title={gettext('Close')} icon={<CloseIcon />} size="xs" noBorder onClick={()=>{
        layoutDocker.close(panelData.activeId);
      }} style={{marginRight: '-4px'}}/>
    </Box>
  );
}
DialogClose.propTypes = {
  panelData: PropTypes.object
};

function getDialogsGroup() {
  return {
    disableDock: true,
    tabLocked: true,
    floatable: 'singleTab',
    moreIcon: <ExpandMoreIcon style={{height: '0.9em'}} />,
    panelExtra: (panelData) => {
      return <DialogClose panelData={panelData} />;
    }
  };
}

export function getDefaultGroup() {
  return {
    closable: false,
    maximizable: false,
    floatable: false,
    moreIcon: <ExpandMoreIcon style={{height: '0.9em', marginTop: '4px'}} />,
    panelExtra: (panelData, context) => {
      let icon = <ExpandDialogIcon style={{width: '0.7em'}}/>;
      let title = gettext('Maximise');
      if(panelData?.parent?.mode == 'maximize') {
        icon = <MinimizeDialogIcon />;
        title = gettext('Restore');
      }
      return (
        <Box
          sx={{
            display: 'flex',
            alignItems: 'center'
          }}>
          {Boolean(panelData.maximizable) && <PgIconButton title={title} icon={icon} size="xs" noBorder onClick={()=>{
            context.dockMove(panelData, null, 'maximize');
          }} />}
        </Box>
      );
    }
  };
}

export default function Layout({groups, noContextGroups, getLayoutInstance, layoutId, savedLayout, resetToTabPanel, enableToolEvents=false, isLayoutVisible=true, className, allowAddPanel=false, ...props}) {
  const [[contextPos, contextPanelId, contextExtraMenus], setContextPos] = React.useState([null, null, null]);
  const defaultGroups = React.useMemo(()=>({
    'dialogs': getDialogsGroup(),
    'default': getDefaultGroup(),
    ...groups,
  }), [groups]);
  const layoutDockerObj = React.useMemo(()=>new LayoutDocker(layoutId, props.defaultLayout, resetToTabPanel, noContextGroups), []);
  const prefStore = usePreferences();
  const dynamicTabsStyleRef = useRef();
  const saveAppStateRef = useRef(prefStore?.getPreferencesForModule('misc')?.save_app_state);
  const { deleteToolData } = useApplicationState();

  useEffect(()=>{
    layoutDockerObj.eventBus.registerListener(LAYOUT_EVENTS.REMOVE, (panelId)=>{
      layoutDockerObj.close(panelId);
      deleteToolData(panelId);
    });

    layoutDockerObj.eventBus.registerListener(LAYOUT_EVENTS.CONTEXT, (e, id, extraMenus)=>{
      setContextPos([{x: e.clientX, y: e.clientY}, id, extraMenus]);
    });
  }, []);

  useEffect(()=>{
    const dynamicTabs = prefStore.getPreferencesForModule('browser')?.dynamic_tabs;
    const saveAppState = prefStore?.getPreferencesForModule('misc')?.save_app_state;

    // Add a class to set max width for non dynamic Tabs
    if(!dynamicTabs && !dynamicTabsStyleRef.current) {
      const css = '.dock-tab:not(div.dock-tab-active) { max-width: 180px; }',
        head = document.head || document.getElementsByTagName('head')[0];

      dynamicTabsStyleRef.current = document.createElement('style');
      head.appendChild(dynamicTabsStyleRef.current);
      dynamicTabsStyleRef.current.appendChild(document.createTextNode(css));
    } else if(dynamicTabs && dynamicTabsStyleRef.current) {
      dynamicTabsStyleRef.current.remove();
      dynamicTabsStyleRef.current = null;
    }

    if(!saveAppState && saveAppStateRef.current){
      layoutDockerObj.saveLayout();
    }
    saveAppStateRef.current = saveAppState;

  }, [prefStore]);

  const getTabMenuItems = (panelId)=>{
    const ret = [];
    if(panelId) {
      const panelData = layoutDockerObj?.find(panelId);
      if(_.isUndefined(panelData.tabs)) {
        if(panelData.internal.closable) {
          ret.push({
            label: gettext('Close'),
            callback: ()=>{
              layoutDockerObj.close(panelId);
            }
          });
        }
        if(panelData.parent?.tabs?.length > 1) {
          ret.push({
            label: gettext('Close Others'),
            callback: ()=>{
              layoutDockerObj.closeAll(panelId, true);
            }
          });
        }
        if(layoutDockerObj.getClosableTabsToTheRight(panelId).length) {
          ret.push({
            label: gettext('Close to the Right'),
            callback: ()=>{
              layoutDockerObj.closeToTheRight(panelId);
            }
          });
        }
      }
      ret.push({
        label: gettext('Close All'),
        callback: ()=>{
          layoutDockerObj.closeAll(panelId);
        }
      });
      if(panelData.internal?.renamable) {
        ret.push({
          type: 'separator',
        }, {
          label: gettext('Rename'),
          callback: ()=>{
            showRenameTab(panelId, layoutDockerObj);
          }
        });
      }

      // Closed default tabs that can be re-opened, e.g. the Scratch Pad
      const closedTabs = allowAddPanel ? flatDefaultLayout.filter(
        (t) => t.internal?.closable && !layoutDockerObj.isTabOpen(t.id)
      ) : [];
      if(closedTabs.length > 0) {
        ret.push({
          type: 'separator',
        }, {
          label: gettext('Add Panel'),
          getMenuItems: () => closedTabs.map((tab) => ({
            label: tab.internal?.title || tab.id,
            callback: () => {
              layoutDockerObj.reopenDefaultTab(tab.id, panelId);
              layoutDockerObj.focus(tab.id);
            }
          }))
        });
      }
    }
    return ret;
  };

  const saveTab = (tab) => {
  // 'tab' here is the full TabData object, potentially with 'title', 'content', etc.
  // We only want to save the 'id' and any custom properties needed by loadTab.
    const savedTab = { id: tab.id };
    if (saveAppStateRef.current && tab.metaData && !BROWSER_PANELS.DEBUGGER_TOOL.includes(tab.id.split('_')[0])) {
    // add custom properties that were part of the original TabBase
      const updatedMetaData = {
        ...tab.metaData,
        tabParams: {
          ...( tab.metaData.tabParams || {}),
          cached: tab?.cached,
          internal: tab?.internal,
          workSpace: layoutDockerObj?.layoutId.split('-')[1] || WORKSPACES.DEFAULT
        },
        restore: true,
      };
      savedTab.metaData = updatedMetaData;
    }
    return savedTab;
  };

  const flatDefaultLayout = useMemo(()=>{
    const flat = [];
    const flattenLayout = (box)=>{
      box?.children?.forEach((child)=>{
        if(child.children) {
          flattenLayout(child);
        }
        else {
          flat.push(...(child.tabs ?? []));
        }
      });
    };
    flattenLayout(props.defaultLayout?.dockbox);
    return flat;
  }, [props.defaultLayout]);

  const loadTab = (tab)=>{
    const tabData = flatDefaultLayout.find((t)=>t.id == tab.id);
    if(!tabData && tab.metaData) {
      return LayoutDocker.getPanel(getToolTabParams(tab.id, tab.metaData.toolUrl, tab.metaData.formParams, tab.metaData.tabParams, tab.metaData?.restore));
    }
    return tabData;
  };

  const contextMenuItems = getTabMenuItems(contextPanelId)
    .concat(contextExtraMenus ? [{type: 'separator'}, ...contextExtraMenus] : []);

  return (
    <ApplicationStateProvider>
      <LayoutDockerContext.Provider value={layoutDockerObj}>
        <Box
          className={className}
          sx={{
            height: '100%',
            width: '100%',
            display: isLayoutVisible ? 'initial' : 'none'
          }}>
          {useMemo(()=>(<DockLayout
            style={{
              height: '100%',
            }}
            ref={(obj)=>{
              if(obj) {
                layoutDockerObj.layoutObj = obj;
                getLayoutInstance?.(layoutDockerObj);
                layoutDockerObj.loadLayout(savedLayout);
              }
            }}
            loadTab={loadTab}
            saveTab={saveTab}
            groups={defaultGroups}
            onLayoutChange={(l, currentTabId, direction)=>{
              if(layoutDockerObj._suppressLayoutChange) {
                return;
              }
              if(Object.values(LAYOUT_EVENTS).indexOf(direction) > -1) {
                layoutDockerObj.eventBus.fireEvent(LAYOUT_EVENTS[direction.toUpperCase()], currentTabId);
                layoutDockerObj.saveLayout(l);
              } else if(direction && direction != 'update') {
                layoutDockerObj.eventBus.fireEvent(LAYOUT_EVENTS.CHANGE, currentTabId);
                layoutDockerObj.saveLayout(l);
              }
            }}
            {...props}
          />), [])}
        </Box>
        <div id="layout-portal"></div>
        <ContextMenu menuItems={contextMenuItems} position={contextPos} onClose={()=>setContextPos([null, null, null])}
          label="Layout Context Menu" />
        {enableToolEvents && <>
          <UtilityView dockerObj={layoutDockerObj} />
          <ToolView dockerObj={layoutDockerObj} />
        </>}
      </LayoutDockerContext.Provider>
    </ApplicationStateProvider>
  );
}

Layout.propTypes = {
  groups: PropTypes.object,
  defaultLayout: PropTypes.object,
  noContextGroups: PropTypes.array,
  getLayoutInstance: PropTypes.func,
  layoutId: PropTypes.string,
  savedLayout: PropTypes.string,
  resetToTabPanel: PropTypes.string,
  enableToolEvents: PropTypes.bool,
  isLayoutVisible: PropTypes.bool,
  className: PropTypes.string,
  allowAddPanel: PropTypes.bool
};


export const LAYOUT_EVENTS = {
  INIT: 'init',
  ACTIVE: 'active',
  REMOVE: 'remove',
  FLOAT: 'float',
  FRONT: 'front',
  MAXIMIZE: 'maximize',
  MOVE: 'move',
  CLOSING: 'closing',
  CONTEXT: 'context',
  CHANGE: 'change',
  REFRESH_TITLE: 'refresh-title',
  RESET: 'reset'
};
