/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { getNodeListByName } from '../../../../browser/static/js/node_ajax';
import getApiInstance from 'sources/api_instance';
import {retrieveAncestorOfTypeServer} from 'sources/tree/tree_utils';
import RestoreSchema, {getRestoreSaveOptSchema, getRestoreDisableOptionSchema, getRestoreMiscellaneousSchema, getRestoreTypeObjSchema, getRestoreSectionSchema, confirmReplaceOnSaveError, refreshWhenJobEnds, TARGET_MODE_NEW_DATABASE} from './restore.ui';
import pgAdmin from 'sources/pgadmin';
import { AllPermissionTypes } from '../../../../browser/static/js/constants';

define('tools.restore', [
  'sources/gettext', 'sources/url_for', 'pgadmin.browser',
  'tools/restore/static/js/menu_utils', 'sources/nodes/supported_database_node',
], function(
  gettext, url_for, pgBrowser, menuUtils, supportedNodes
) {

  // if module is already initialized, refer to that.
  if (pgBrowser.Restore) {
    return pgBrowser.Restore;
  }

  // Create an Object Restore of pgBrowser class
  pgBrowser.Restore = {
    init: function() {
      if (this.initialized)
        return;

      this.initialized = true;

      const toolsMenuNodes = [
        ...menuUtils.restoreSupportedNodes,
        ...menuUtils.restoreNewDatabaseNodes,
      ];

      // Define the nodes on which the menus to be appear
      let menus = [{
        name: 'restore_object',
        module: this,
        applies: ['tools'],
        callback: 'restoreObjects',
        priority: 2,
        label: gettext('Restore...'),
        icon: 'fa fa-upload',
        below: true,
        enable: supportedNodes.enabled.bind(
          null, pgBrowser.tree, toolsMenuNodes
        ),
        data: {
          data_disabled: gettext('Please select any schema or table from the object explorer to Restore data.'),
        },
        permission: AllPermissionTypes.TOOLS_RESTORE,
      }];

      for (let sup_node_val of menuUtils.restoreSupportedNodes) {
        menus.push({
          name: 'restore_' + sup_node_val,
          node: sup_node_val,
          module: this,
          applies: ['context'],
          callback: 'restoreObjects',
          priority: 2,
          label: gettext('Restore...'),
          enable: supportedNodes.enabled.bind(
            null, pgBrowser.tree, menuUtils.restoreSupportedNodes
          ),
          permission: AllPermissionTypes.TOOLS_RESTORE,
        });
      }

      menus.push({
        name: 'restore_coll_database',
        node: 'coll-database',
        module: this,
        applies: ['context'],
        callback: 'restoreObjects',
        priority: 2,
        label: gettext('Restore...'),
        enable: supportedNodes.enabled.bind(
          null, pgBrowser.tree, menuUtils.restoreNewDatabaseNodes
        ),
        permission: AllPermissionTypes.TOOLS_RESTORE,
      });

      pgBrowser.add_menus(menus);
      return this;
    },
    getUISchema: function(treeItem, targetMode, sid) {
      let treeNodeInfo = pgBrowser.tree.getTreeNodeHierarchy(treeItem);
      const selectedNode = pgBrowser.tree.selected();
      let itemNodeData = pgBrowser.tree.findNodeByDomElement(selectedNode).getData();

      return new RestoreSchema(
        ()=>getRestoreSectionSchema({selectedNodeType: itemNodeData._type, targetMode}),
        ()=>getRestoreTypeObjSchema({selectedNodeType: itemNodeData._type, targetMode}),
        ()=>getRestoreSaveOptSchema({nodeInfo: treeNodeInfo, targetMode}),
        ()=>getRestoreDisableOptionSchema({nodeInfo: treeNodeInfo}),
        ()=>getRestoreMiscellaneousSchema({nodeInfo: treeNodeInfo}),
        {
          role: ()=>getNodeListByName('role', treeNodeInfo, itemNodeData),
          nodeType: itemNodeData._type,
          targetMode,
          archiveInfo: targetMode ? (file)=>this.archiveInfo(sid, file) : null,
        },
        treeNodeInfo,
        pgBrowser
      );
    },
    archiveInfo: function(sid, file) {
      return getApiInstance().post(
        url_for('restore.archive_info', {'sid': sid}), {file}
      ).then((res)=>{
        if(!res.data.success) {
          throw new Error(res.data.errormsg);
        }
        return res.data.data;
      });
    },
    setExtraParameters: function(treeInfo, nodeData, targetMode) {
      if(targetMode) {
        return {target_mode: targetMode, save_btn_icon: 'upload'};
      }
      let extraData = {};
      extraData['database'] = treeInfo.database._label;

      if('schema' in treeInfo) {
        extraData['schemas'] = [treeInfo.schema._label];
      }

      if('table' in treeInfo) {
        extraData['tables'] = [nodeData._label];
      }

      if('function' in treeInfo) {
        extraData['functions'] = [nodeData._label];
      }
      extraData['save_btn_icon'] = 'upload';
      return extraData;
    },
    url_for_utility_exists: function(id){
      return url_for('restore.utility_exists', {
        'sid': id,
      });
    },
    /* As UtilityView's default onSave, then refresh Databases once the job
     * ends so the restored database appears. */
    startNewDatabaseJob: function(res, collItem) {
      if(res.errormsg) {
        pgAdmin.Browser.notifier.alertText(gettext('Error'), gettext(res.errormsg));
        return;
      }
      if(!res.data?.job_id) {
        return;
      }
      const bgProcessManager = pgAdmin.Browser.BgProcessManager;
      bgProcessManager.startProcess(res.data.job_id, res.data.desc);
      refreshWhenJobEnds(bgProcessManager, res.data.job_id, ()=>{
        pgBrowser.Events.trigger('pgadmin:browser:tree:refresh', collItem);
      });
    },
    restoreObjects: function(_action, treeItem) {
      let that = this,
        tree = pgBrowser.tree,
        i = treeItem || tree.selected(),
        data = i ? tree.itemData(i) : undefined,
        treeNodeInfo = pgBrowser.tree.getTreeNodeHierarchy(treeItem),
        targetMode = menuUtils.restoreNewDatabaseNodes.includes(data?._type) ?
          TARGET_MODE_NEW_DATABASE : undefined;

      const serverInformation = retrieveAncestorOfTypeServer(pgBrowser, treeItem, gettext('Restore Error')),
        sid = serverInformation._type == 'database' ? serverInformation._pid : serverInformation._id,
        api = getApiInstance(),
        utility_exists_url = that.url_for_utility_exists(sid);

      return api({
        url: utility_exists_url,
        method: 'GET'
      }).then((res)=>{
        if (!res.data.success) {
          pgAdmin.Browser.notifier.alertText(
            gettext('Utility not found'),
            gettext(res.data.errormsg)
          );
          return;
        }

        let schema = that.getUISchema(treeItem, targetMode, sid);
        let urlShortcut = 'restore.create_job',
          urlBase =  url_for(urlShortcut, {
            'sid': sid,
          }),
          extraData = that.setExtraParameters(treeNodeInfo, data, targetMode);

        let sqlHelpUrl = 'backup.html',
          helpUrl = url_for('help.static', {
            'filename': 'restore_dialog.html',
          });

        let title = gettext(`Restore (${pgBrowser.Nodes[data._type].label}: ${data.label})`),
          targetProps = {};
        if(targetMode) {
          title = gettext('Restore to New Database (Server: %s)', treeNodeInfo.server.label);
          targetProps = {
            onSaveError: confirmReplaceOnSaveError(
              pgAdmin.Browser.notifier, treeNodeInfo.server.label),
            onSave: (res)=>that.startNewDatabaseJob(res, i),
          };
        }

        pgAdmin.Browser.Events.trigger('pgadmin:utility:show', treeItem,
          title, {
            schema, extraData, urlBase, sqlHelpUrl, helpUrl, saveBtnName: gettext('Restore'),
            ...targetProps,
          }, pgAdmin.Browser.stdW.md
        );
      }).catch(()=>{
        pgAdmin.Browser.notifier.alert(
          gettext('Utility not found'),
          gettext('Failed to fetch Utility information')
        );
      });
    },
  };
  return pgBrowser.Restore;
});
