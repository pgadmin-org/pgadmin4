/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import _ from 'lodash';
import { FileType } from 'react-aspen';
import getApiInstance from '../api_instance';
import usePreferences from '../../../preferences/static/js/store';

// Objects that belong to the server rather than to a database, and the
// collection node that lists them.
const SERVER_COLLECTIONS = {
  'DATABASE': 'coll-database',
  'ROLE': 'coll-role',
  'TABLESPACE': 'coll-tablespace',
};

/*
 * Brings the loaded part of the Object Explorer up to date after objects were
 * changed outside of it. Unlike a refresh, which reloads a node and collapses
 * everything below it, only the nodes that differ are added, updated or
 * removed, so what the user has expanded and selected is kept.
 */
export class TreeSync {
  constructor(pgBrowser) {
    this.pgBrowser = pgBrowser;
    this.queue = Promise.resolve();
  }

  // Commands are the command tags of the statements which were run, such as
  // CREATE TABLE. One sync runs at a time, as they change the same nodes.
  sync(sid, did, commands) {
    this.queue = this.queue
      .then(() => this.syncObjects(sid, did, commands))
      .catch((error) => console.error('Failed to update the Object Explorer:', error));
    return this.queue;
  }

  async syncObjects(sid, did, commands) {
    const server = this.findServer(sid);
    if (!server) return;

    const collections = _.uniq(commands.map(
      (command) => SERVER_COLLECTIONS[command.split(' ').pop()]
    ));

    for (const type of _.compact(collections)) {
      const collection = this.findChild(server, (d) => d._type === type);
      if (collection) {
        await this.syncNode(collection, false);
      }
    }

    // Some of the commands changed objects of the database.
    if (collections.includes(undefined)) {
      const databases = this.findChild(server, (d) => d._type === 'coll-database');
      const database = databases && this.findChild(databases, (d) => d._id == did);
      if (database) {
        await this.syncNode(database);
      }
    }

    // Menus may depend on the nodes which were changed.
    this.pgBrowser.enable_disable_menus();
  }

  findChild(item, condition) {
    const tree = this.pgBrowser.tree;
    return tree.children(item)?.find((child) => condition(tree.itemData(child)));
  }

  findServer(sid) {
    for (const group of this.pgBrowser.tree?.children() ?? []) {
      const server = this.findChild(group, (d) => d._type === 'server' && d._id == sid);
      if (server) return server;
    }
    return null;
  }

  async syncNode(item, recurse=true) {
    const tree = this.pgBrowser.tree;

    if (item.type !== FileType.Directory) return;

    // Children which are not shown are loaded again when the node is opened.
    if (!tree.isOpen(item)) {
      await this.unload(item);
      return;
    }

    // The collections below an object only change when empty ones are hidden.
    if (tree.itemData(item)._type.startsWith('coll-') || usePreferences.getState()
      .getPreferences('browser', 'show_empty_coll_nodes')?.value === false) {
      await this.syncChildren(item);
    }

    if (recurse) {
      for (const child of tree.children(item) ?? []) {
        await this.syncNode(child);
      }
    }
  }

  async unload(item) {
    const tree = this.pgBrowser.tree;

    if (!item.children) return;

    if (item.children.some((child) => this.hasSelection(child))) {
      await tree.select(item);
    }
    if (item.children.length === 0) {
      item._children = null;
    } else {
      await tree.unload(item);
    }
  }

  // Updates the children of an expanded node.
  async syncChildren(item) {
    const tree = this.pgBrowser.tree;
    let nodes;

    try {
      // The node has no children to compare with whilst it is being loaded,
      // e.g. as the user has refreshed it.
      do {
        await item.hardReloadPromise;
        const res = await getApiInstance().get(
          tree.manageTree.getChildrenUrl(item.path), {timeout: 30000});
        nodes = _.keyBy(_.values(res.data.data), 'id');
      } while (item.hardReloadPromise);
    } catch (error) {
      console.error('Failed to fetch the tree nodes:', error);
      return;
    }

    // The node may have been closed or removed in the meantime.
    if (item.disposed) return;
    if (!tree.isOpen(item)) {
      await this.unload(item);
      return;
    }

    const children = tree.children(item) ?? [];
    const [kept, removed] = _.partition(
      children, (child) => tree.itemData(child).id in nodes);
    const added = _.omit(nodes, kept.map((child) => tree.itemData(child).id));

    if (removed.some((child) => this.hasSelection(child))) {
      await tree.select(item);
    }

    // Nodes can't be added one by one to a node without any children, as that
    // loads all of them.
    if (kept.length === 0 && !_.isEmpty(added)) {
      await tree.refresh(item);
      return;
    }

    for (const child of removed) {
      await tree.remove(child);
    }
    for (const child of kept) {
      await this.updateNode(child, nodes[tree.itemData(child).id]);
    }
    for (const node of _.values(added)) {
      await tree.append(item, node);
    }
  }

  async updateNode(item, node) {
    const tree = this.pgBrowser.tree;
    const oldData = tree.itemData(item);
    // The label is escaped, and the type replaced, when a node is added.
    const newData = _.omit(node, ['label', 'type']);

    if (oldData._label === node.label && _.isMatch(oldData, newData)) return;

    const data = {
      ...oldData, ...newData, _label: node.label, label: _.escape(node.label),
    };
    data.info_label = this.pgBrowser.Nodes[data._type]?.getNodeInfoLabel(data);

    await tree.update(item, data);
    await tree.setLabel(item, {label: data._label, info_label: data.info_label});
    await tree.addIcon(item, {icon: data.icon});
    tree.resortItem(item, data.label);
  }

  // Whether the selected node is the item or is below it.
  hasSelection(item) {
    let selected = this.pgBrowser.tree.selected();
    while (selected) {
      if (selected === item) return true;
      selected = selected.parent;
    }
    return false;
  }
}
