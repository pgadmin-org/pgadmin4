/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import url_for from 'sources/url_for';
import pgAdmin from 'sources/pgadmin';
import _ from 'lodash';
import { FileType } from 'react-aspen';
import { findInTree } from './tree';
import gettext from 'sources/gettext';

import { unix } from 'path-fx';
import getApiInstance, { parseApiError } from '../api_instance';

const CONNECTION_LOST_INFO = ['CONNECTION_LOST', 'SSH_TUNNEL_CONNECTION_LOST'];

export class ManageTreeNodes {
  constructor() {
    this.tree = {};
    this.tempTree = new TreeNode(undefined, {});
    this.serverChecks = new Map();
    this.reconnectPending = new WeakSet();
  }

  public init = (_root: string) => new Promise((res) => {
    const node = {parent: null, children: [], data: null};
    this.tree = {};
    this.tree[_root] = {name: 'root', type: FileType.Directory, metadata: node};
    res();
  });

  public updateNode = (_path, _data)  => new Promise((res) => {
    const item = this.findNode(_path);
    if (item) {
      item.data = {...item.data, ..._data};
      item.name = _data.label;
      item.metadata.data = _data;
    }
    res(true);
  });

  public removeNode = async (_path)  => {
    const item = this.findNode(_path);

    if (item?.parentNode) {
      item.children = [];
      item.parentNode.children.splice(item.parentNode.children.indexOf(item), 1);
    }
    return true;
  };

  findNode(path) {
    if (path === null || path === undefined || path.length === 0 || path == '/browser') {
      return this.tempTree;
    }
    return findInTree(this.tempTree, path);
  }

  public addNode = (_parent: string, _path: string, _data: []) => new Promise((res) => {
    _data.type = _data.inode ? FileType.Directory : FileType.File;
    _data._label = _data.label;

    _data.info_label = pgAdmin.Browser.Nodes[_data._type]?.getNodeInfoLabel(_data);

    _data.label = _.escape(_data.label);

    _data.is_collection = isCollectionNode(_data._type);
    const nodeData = {parent: _parent, children: [], data: _data};

    const tmpParentNode = this.findNode(_parent);
    const treeNode = new TreeNode(_data.id, _data, {}, tmpParentNode, nodeData, _data.type);

    if (tmpParentNode !== null && tmpParentNode !== undefined) tmpParentNode.children.push(treeNode);

    res(treeNode);
  });

  public readNode = async (_path: string) => {
    let temp_tree_path = _path;
    const node = this.findNode(_path);
    const base_url = pgAdmin.Browser.URL;
    const api = getApiInstance();

    if (node && node.children.length > 0) {
      if (node.type !== FileType.File) {
        console.error(node, 'It\'s a leaf node');
        return [];
      }
      else if (node.children.length != 0) {
        return node.children;
      }
    }

    const self = this;
    let url = '';
    if (_path == '/browser') {
      url = url_for('browser.nodes');
    } else {
      const _parent_url = self.generate_url(_path);
      if (node.metadata.data._pid == null ) {
        url = node.metadata.data._type + '/children/' + node.metadata.data._id;
      }
      else if (node.metadata.data._type.includes('coll-')) {
        const _type = node.metadata.data._type.replace('coll-', '');
        url = _type + '/nodes/' + _parent_url + '/';
      }
      else {
        url = node.metadata.data._type + '/children/' + _parent_url + '/' + node.metadata.data._id;
      }

      url = base_url + url;

      temp_tree_path = node.path;

      if (node.metadata.data._type == 'server' && !node.metadata.data.connected) {
        url = null;
      }
    }

    let treeData = [];
    if (url) {
      try {
        const res = await api.get(url, {timeout: 30000});
        treeData = res.data.data;
      } catch (error) {
        /* react-aspen does not handle reject case */
        console.error(error);
        // The node was removed while it was loading.
        if (this.findNode(_path) !== node) return [];
        const isConnectionLost =
          (error.response?.status === 503 &&
            CONNECTION_LOST_INFO.includes(error.response?.data?.info)) ||
          // Axios client-side timeout has no error.response — treat it
          // as a likely connection loss so the reconnect dialog still
          // triggers when the server hangs on a recently-dead socket
          // (before TCP keepalives detect it).
          error.code === 'ECONNABORTED';
        if (isConnectionLost) {
          // Connection dropped while idle.  Walk up to the server node
          // and mark it disconnected, then show a reconnect prompt so
          // the user can re-establish instead of seeing a silent
          // spinner.
          let serverNode = node;
          while (serverNode) {
            const d = serverNode.metadata?.data ?? serverNode.data;
            if (d?._type === 'server') break;
            serverNode = serverNode.parentNode ?? null;
          }
          const getServerData = () => serverNode
            ? (serverNode.metadata?.data ?? serverNode.data)
            : null;
          // The tree functions need the item shown for the node.
          const serverItem = serverNode?.domNode;
          // When a server has multiple expanded children, every in-flight
          // child-load request will fail independently.  Guard per server
          // item so we only show one reconnect dialog at a time instead of
          // stacking them.
          if (serverItem && this.reconnectPending.has(serverItem)) return [];
          // Only this node, or its database, may have failed.
          const serverConnected = serverItem ?
            await this.isServerConnected(serverItem, getServerData()) : null;
          // The prompt may have been shown, or answered, in the meantime.
          if (this.findNode(_path) !== node ||
              (serverItem && this.reconnectPending.has(serverItem))) return [];
          if (serverConnected) {
            pgAdmin.Browser.notifier.error(
              error.response ? parseApiError(error) : error.message);
            return [];
          }
          // A refresh can set connected to false without the event, so it
          // does not tell whether the heartbeat has been stopped.
          let disconnected = false;
          const setDisconnected = () => {
            const data = getServerData();
            if (!data) return;
            disconnected = true;
            data.connected = false;
            pgAdmin.Browser.tree.addIcon(serverItem, {
              icon: data.shared && pgAdmin.server_mode == 'True'
                ? 'icon-shared-server-not-connected'
                : 'icon-server-not-connected',
            });
            // This stops the heartbeat of the server.
            pgAdmin.Browser.Events.trigger(
              'pgadmin:server:disconnect', {item: serverItem, data}, false
            );
          };
          if (serverItem) {
            this.reconnectPending.add(serverItem);
            if (serverConnected === false) setDisconnected();
          }
          // Closing the server has to wait for the answer: a node expands its
          // parents once it has loaded, even if there was an error.  Its
          // children are removed, so that they are loaded again when it is
          // connected, and must not stay selected.
          const closeServer = async () => {
            await pgAdmin.Browser.tree.select(serverItem);
            await pgAdmin.Browser.tree.unload(serverItem);
          };
          const message = serverConnected === null
            ? gettext('The connection to the server may have been lost. Would you like to reconnect? Reconnecting will close any Query Tool connections to this server.')
            : gettext('The connection to the server has been lost. Would you like to reconnect?');
          let confirmed = false;
          pgAdmin.Browser.notifier.confirm(
            gettext('Connection lost'),
            message,
            async () => {
              confirmed = true;
              if (!serverItem) return;
              try {
                if (this.findNode(serverNode.path) !== serverNode) return;
                // When the check was inconclusive, the backend may still hold
                // a hung connection that connect() would reuse; disconnect
                // first so the new connect opens a fresh connection.
                const currentData = getServerData();
                if (serverConnected === null && currentData?.connected) {
                  const res = await getApiInstance().delete(
                    pgAdmin.Browser.Nodes['server'].generate_url(
                      serverItem, 'connect', currentData, true
                    ),
                    {timeout: 30000}
                  );
                  if (res.data?.success !== undefined && !res.data.success) {
                    pgAdmin.Browser.notifier.error(
                      res.data.errormsg || gettext('Server could not be disconnected.')
                    );
                    return;
                  }
                  // The connection is closed even if the node was replaced.
                  setDisconnected();
                  if (this.findNode(serverNode.path) !== serverNode) return;
                }
                if (!disconnected) setDisconnected();
                await closeServer();
                // Re-open (connect) the server node in the tree which
                // will trigger the standard connect-to-server flow
                // including any password prompts.
                await pgAdmin.Browser.tree.toggle(serverItem);
              } catch (err) {
                pgAdmin.Browser.notifier.error(
                  (err.response ? parseApiError(err) : null) ||
                    err.message ||
                    gettext('Server could not be disconnected.')
                );
              } finally {
                this.reconnectPending.delete(serverItem);
              }
            },
            () => {
              // This is also called when the dialog closes after a Yes.
              if (confirmed || !serverItem || !this.reconnectPending.has(serverItem)) return;
              this.reconnectPending.delete(serverItem);
              // Keep the nodes if it is not known that the connection is lost.
              if (!getServerData()?.connected && this.findNode(serverNode.path) === serverNode) {
                closeServer();
              }
            },
          );
        } else {
          pgAdmin.Browser.notifier.error(parseApiError(error)||'Node Load Error...');
        }
        return [];
      }
      // The node was removed while it was loading, its path may belong to a
      // new node now.
      if (this.findNode(_path) !== node) return [];
    }

    for (const idx in treeData) {
      const _node: any = treeData[idx];
      const _pathl = unix.join(_path, _node.id);
      await self.addNode(temp_tree_path, _pathl, _node);
    }
    if (node.children.length > 0) return node.children;
    else {
      if (node.data && node.data._type == 'server' && node.data.connected) {
        pgAdmin.Browser.notifier.info(gettext('Server children are not available.'
        +' Please check these nodes are not hidden through the preferences setting `Browser > Nodes`.'), null);
      }
      return [];
    }
  };

  // Nodes which fail at the same time share the check of their server, so that
  // the user is only asked once.
  isServerConnected = (item, data) => {
    if (!this.serverChecks.has(item)) {
      const check = this.checkServer(item, data);
      this.serverChecks.set(item, check);
      // Remove after awaiting callers have resumed and marked reconnectPending.
      check.then(() => {}, () => {}).finally(() => this.serverChecks.delete(item));
    }
    return this.serverChecks.get(item);
  };

  // Returns null if it could not be found out, e.g. the connection is busy.
  // Loading the children of the server pings it.  Unlike a request for its
  // connection status, this never closes the connections of other tools.
  checkServer = async (item, data) => {
    try {
      await getApiInstance().get(
        pgAdmin.Browser.Nodes['server'].generate_url(item, 'children', data, true),
        {timeout: 10000});
      return true;
    } catch (error) {
      return CONNECTION_LOST_INFO
        .includes(error.response?.data?.info) ? false : null;
    }
  };

  public generate_url = (path: string) => {
    let _path = path;
    const _parent_path = [];
    let _partitions = [];
    while(_path != '/') {
      const node = this.findNode(_path);
      const _parent = unix.dirname(_path);
      if(node.parentNode && node.parentNode.path == _parent) {
        if (node.parentNode.metadata.data !== null && !node.parentNode.metadata.data._type.includes('coll-'))
          if(node.parentNode.metadata.data._type.includes('partition')) {
            _partitions.push(node.parentNode.metadata.data._id);
          } else {
            _parent_path.push(node.parentNode.metadata.data._id);
          }
      }
      _path = _parent;
    }
    _partitions = _partitions.reverse();
    // Replace the table with the last partition as in reality partition node is not child of the table
    if(_partitions.length > 0) _parent_path[0]  = _partitions[_partitions.length-1];

    _parent_path.reverse();
    return _parent_path.join('/');
  };
}



export class TreeNode {
  constructor(id, data, domNode, parent, metadata, type) {
    this.id = id;
    this.data = data;
    this.setParent(parent);
    this.children = [];
    this.domNode = domNode;
    this.metadata = metadata;
    this.name = metadata ? metadata.data.label : '';
    this.type = type || undefined;
  }

  hasParent() {
    return this.parentNode !== null && this.parentNode !== undefined;
  }

  parent() {
    return this.parentNode;
  }

  setParent(parent) {
    this.parentNode = parent;
    this.path = this.id;
    if (this.id)
      if (parent !== null && parent !== undefined && parent.path !== undefined) {
        this.path = parent.path + '/' + this.id;
      } else {
        this.path =  '/browser/' + this.id;
      }
  }

  getData() {
    if (this.data === undefined) {
      return undefined;
    } else if (this.data === null) {
      return null;
    }
    return {...this.data};
  }

  getHtmlIdentifier() {
    return this.domNode;
  }

  /*
   * Find the ancestor with matches this condition
   */
  ancestorNode(condition) {
    let node = this;

    while (node.hasParent()) {
      node = node.parent();
      if (condition(node)) {
        return node;
      }
    }

    return null;
  }

  /**
   * Given a condition returns true if the current node
   * or any of the parent nodes condition result is true
   */
  anyFamilyMember(condition) {
    if(condition(this)) {
      return true;
    }

    return this.ancestorNode(condition) !== null;
  }
  anyParent(condition) {
    return this.ancestorNode(condition) !== null;
  }

  reload(tree) {
    return new Promise((resolve)=>{
      this.unload(tree)
        .then(()=>{
          tree.setInode(this.domNode);
          tree.deselect(this.domNode);
          setTimeout(() => {
            tree.selectNode(this.domNode);
          }, 0);
          resolve();
        });
    });
  }

  unload(tree) {
    return new Promise((resolve, reject)=>{
      this.children = [];
      tree.unload(this.domNode)
        .then(
          ()=>{
            resolve(true);
          },
          ()=>{
            reject(new Error());
          });
    });
  }


  open(tree, suppressNoDom) {
    return new Promise((resolve, reject)=>{
      if(suppressNoDom && (this.domNode == null || typeof(this.domNode) === 'undefined')) {
        resolve(true);
      } else if(tree.isOpen(this.domNode)) {
        resolve(true);
      } else {
        tree.open(this.domNode).then(() => resolve(true), () => reject(new Error(true)));
      }
    });
  }

}

export function isCollectionNode(node) {
  if (pgAdmin.Browser.Nodes && node in pgAdmin.Browser.Nodes) {
    if (pgAdmin.Browser.Nodes[node].is_collection !== undefined) return pgAdmin.Browser.Nodes[node].is_collection;
    else return false;
  }
  return false;
}
