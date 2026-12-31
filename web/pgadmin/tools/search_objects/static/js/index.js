/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import pgAdmin from 'sources/pgadmin';
import pgBrowser from 'top/browser/static/js/browser';
import gettext from 'sources/gettext';
import SearchObjects from './SearchObjects';
import usePreferences from '../../../../preferences/static/js/store';
import {resolveSearchTarget} from './searchTarget';
import {getPanelTitle} from '../../../sqleditor/static/js/sqleditor_title';
import { BROWSER_PANELS } from '../../../../browser/static/js/constants';

/* eslint-disable */
/* This is used to change publicPath of webpack at runtime for loading chunks */
/* Do not add let, var, const to this variable */
__webpack_public_path__ = window.resourceBasePath;
/* eslint-enable */

export default class SearchObjectModule {
  static instance;

  static getInstance(...args) {
    if(!SearchObjectModule.instance) {
      SearchObjectModule.instance = new SearchObjectModule(...args);
    }
    return SearchObjectModule.instance;
  }

  init() {
    if(this.initialized)
      return;
    this.initialized = true;

    const rememberDatabase = (item)=>{
      if(!this.rememberLastTime() || !item?.path) return;
      const treeNode = pgBrowser.tree.findNode(item.path);
      const databaseItem = treeNode?.getData()?._type === 'database' ? treeNode :
        treeNode?.ancestorNode((ancestor)=>ancestor.getData()?._type === 'database');
      const database = databaseItem?.getData();
      if(database?.connected && database.allowConn) {
        this.lastDatabasePath = databaseItem.path;
      }
    };
    this.rememberDatabase = rememberDatabase;
    pgBrowser.Events.on('pgadmin-browser:node:selected', rememberDatabase);
    pgBrowser.Events.on('pgadmin:database:connected', rememberDatabase);

    // Define the nodes on which the menus to be appear
    let menus = [{
      name: 'search_objects',
      module: this,
      applies: ['tools'],
      callback: 'show_search_objects',
      enable: this.search_objects_enabled,
      priority: 3,
      label: gettext('Search Objects...'),
      data: {
        data_disabled: gettext('Please select a database from the object explorer to search the database objects.'),
      },
      permission: 'tools_search_objects',
      shortcut_preference: ['browser', 'sub_menu_search_objects'],
    }];

    pgBrowser.add_menus(menus);
  }

  rememberLastTime() {
    return usePreferences.getState().getPreferencesForModule('browser').remember_last_selection;
  }

  searchTarget(item, node) {
    return resolveSearchTarget(pgBrowser.tree, item, node, pgAdmin.unsupported_nodes,
      this.rememberLastTime() ? this.lastDatabasePath : undefined);
  }

  search_objects_enabled(obj, item) {
    return Boolean(this.searchTarget(item, obj));
  }

  show_search_objects(action, treeItem) {
    const nodeData = this.searchTarget(treeItem, pgBrowser.tree.itemData(treeItem));
    if(!nodeData) return;
    this.rememberDatabase(treeItem);
    const panelTitle = gettext('Search Objects - ') + getPanelTitle(pgBrowser, null, null, nodeData);
    const panelId = BROWSER_PANELS.SEARCH_OBJECTS;
    pgAdmin.Browser.docker.default_workspace.openDialog({
      id: panelId,
      title: panelTitle,
      manualClose: false,
      content: (
        <SearchObjects nodeData={nodeData}/>
      )
    }, pgAdmin.Browser.stdW.md, pgAdmin.Browser.stdH.lg);
  }
}

if(!pgAdmin.Tools) {
  pgAdmin.Tools = {};
}

pgAdmin.Tools.SearchObjects = SearchObjectModule.getInstance();

module.exports = {
  SearchObjects: pgAdmin.Tools.SearchObjects,
};
