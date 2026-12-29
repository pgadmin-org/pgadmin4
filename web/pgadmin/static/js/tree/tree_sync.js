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
import gettext from 'sources/gettext';
import getApiInstance, { parseApiError } from '../api_instance';
import usePreferences from '../../../preferences/static/js/store';

/*
 * Brings the loaded part of the Object Explorer up to date after objects were
 * changed outside of it. Unlike a refresh, which reloads a node and collapses
 * everything below it, only the nodes that differ are added, updated or
 * removed, so what the user has expanded and selected is kept.
 */
export class TreeSync {
  constructor(pgBrowser) {
    this.pgBrowser = pgBrowser;
    this.queues = {};
  }

  // Commands are the command tags of the statements which were run, such as
  // CREATE TABLE. One sync runs at a time for each server, as they change the
  // same nodes. Updates waiting for the same server and database are merged.
  sync(sid, did, commands) {
    if (!commands?.length) return Promise.resolve();

    let queue = this.queues[sid];
    if (!queue) {
      queue = this.queues[sid] = {running: false, pending: []};
    }

    let entry = queue.pending.find((item) => item.did == did);
    if (entry) {
      entry.commands = _.union(entry.commands, commands);
    } else {
      let resolve;
      const promise = new Promise((res) => { resolve = res; });
      entry = {did, commands: _.uniq(commands), promise, resolve};
      queue.pending.push(entry);
    }

    if (!queue.running) {
      this.drainQueue(sid);
    }
    return entry.promise;
  }

  async drainQueue(sid) {
    const queue = this.queues[sid];
    if (!queue || queue.running) return;
    queue.running = true;
    try {
      while (queue.pending.length > 0) {
        const entry = queue.pending.shift();
        try {
          await this.syncObjects(sid, entry.did, entry.commands);
        } catch (error) {
          // What is shown may be out of date until the user refreshes it.
          console.error(error);
          this.pgBrowser.notifier.errorText(
            gettext('Failed to update the Object Explorer: %s', parseApiError(error)));
        } finally {
          entry.resolve();
        }
      }
    } finally {
      queue.running = false;
      if (queue.pending.length === 0) {
        delete this.queues[sid];
      }
    }
  }

  // Maps the SQL object name (e.g. DATABASE, RESOURCE GROUP) of each
  // collection directly below a server to its collection type.
  serverCollections() {
    const nodes = this.pgBrowser.Nodes ?? {};
    const collections = {};
    for (const [type, def] of Object.entries(nodes)) {
      if (!def?.is_collection || !def.node) continue;
      const nodeDef = nodes[def.node];
      const parents = _.castArray(nodeDef?.parent_type ?? []);
      if (parents.includes('server')) {
        const object = (def.sql_object ?? nodeDef.sql_object ?? def.node)
          .replaceAll('_', ' ').toUpperCase();
        collections[object] = type;
      }
    }
    return collections;
  }

  async syncObjects(sid, did, commands) {
    const server = this.findServer(sid);
    if (!server) return;

    const serverCollections = this.serverCollections();
    const collections = _.uniq(commands.map(
      (command) => serverCollections[command.replace(/^(CREATE|ALTER|DROP) /, '')]
    ));
    const errors = [];

    const serverCollectionsToSync = _.compact(collections);
    const hideEmpty = usePreferences.getState()
      .getPreferences('browser', 'show_empty_coll_nodes')?.value === false;

    if (serverCollectionsToSync.length > 0 && hideEmpty) {
      await this.syncNode(server, false, errors);
    }

    for (const type of serverCollectionsToSync) {
      const collection = this.findChild(server, (d) => d._type === type);
      if (collection) {
        await this.syncNode(collection, false, errors);
      }
    }

    // Some of the commands changed objects of the database.
    if (collections.includes(undefined)) {
      const databases = this.findChild(server, (d) => d._type === 'coll-database');
      const database = databases && this.findChild(databases, (d) => d._id == did);
      if (database) {
        await this.syncNode(database, true, errors);
      }
    }

    // Menus may depend on the nodes which were changed.
    this.pgBrowser.enable_disable_menus();

    if (errors.length > 0) {
      this.pgBrowser.notifier.errorText(
        gettext('Failed to update the Object Explorer: %s', parseApiError(errors[0])));
    }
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

  // Whether the item and every ancestor below the root are open.
  isVisible(item) {
    const tree = this.pgBrowser.tree;
    for (let node = item; node && !tree.isRootNode(node); node = node.parent) {
      if (!tree.isOpen(node)) return false;
    }
    return true;
  }

  async syncNode(item, recurse=true, errors=[]) {
    const tree = this.pgBrowser.tree;

    if (item.type !== FileType.Directory) return;

    // Children which are not shown are loaded again when the node is opened.
    if (!this.isVisible(item)) {
      await this.unload(item);
      return;
    }

    // The collections below an object only change when empty ones are hidden.
    if (tree.itemData(item)._type.startsWith('coll-') || usePreferences.getState()
      .getPreferences('browser', 'show_empty_coll_nodes')?.value === false) {
      try {
        await this.syncChildren(item);
      } catch (error) {
        console.error(error);
        errors.push(error);
        return;
      }
    }

    if (recurse) {
      for (const child of tree.children(item) ?? []) {
        await this.syncNode(child, true, errors);
      }
    }
  }

  async unload(item) {
    const tree = this.pgBrowser.tree;

    if (!item.children) {
      if (tree.isOpen(item)) {
        await tree.close(item);
      }
      return;
    }

    if (item.children.some((child) => this.hasSelection(child))) {
      await tree.select(item);
    }
    if (item.children.length === 0) {
      if (tree.isOpen(item)) {
        await tree.close(item);
      }
      item._children = null;
    } else {
      await tree.unload(item);
    }
  }

  // Updates the children of an expanded node.
  async syncChildren(item) {
    const tree = this.pgBrowser.tree;
    let nodes;

    // The node has no children to compare with whilst it is being loaded, e.g.
    // as the user has refreshed it.
    do {
      await item.hardReloadPromise;
      const res = await getApiInstance().get(
        tree.manageTree.getChildrenUrl(item.path), {timeout: 30000});
      nodes = _.keyBy(_.values(res.data.data), 'id');
    } while (item.hardReloadPromise);

    // The node may have been closed or removed in the meantime.
    if (item.disposed) return;
    if (!this.isVisible(item)) {
      await this.unload(item);
      return;
    }

    const children = tree.children(item) ?? [];
    // Whether a node can be expanded is fixed when it is added, so it is added
    // again if that changed, e.g. as a database now allows connections.
    const [kept, removed] = _.partition(children, (child) => {
      const node = nodes[tree.itemData(child).id];
      return node && !!node.inode === (child.type === FileType.Directory);
    });
    const added = _.omit(nodes, kept.map((child) => tree.itemData(child).id));
    let selectedId;

    if (removed.some((child) => this.hasSelection(child))) {
      selectedId = tree.itemData(tree.selected()).id;
      await tree.select(item);
    }

    // Nodes can't be added one by one to a node without any children, as that
    // loads all of them.
    if (kept.length === 0 && !_.isEmpty(added)) {
      await tree.manageTree.withChildren(item.path, _.values(nodes), () => tree.refresh(item));
    } else {
      for (const child of removed) {
        await tree.remove(child);
      }
      for (const child of kept) {
        await this.updateNode(child, nodes[tree.itemData(child).id]);
      }
      for (const node of _.values(added)) {
        // Adding a node would open its parent again.
        if (!this.isVisible(item)) {
          await this.unload(item);
          return;
        }
        await tree.append(item, node);
      }
    }

    // Keep the selection on a node which was added again, unless the user has
    // selected another one since.
    const selected = selectedId in added && tree.selected() === item &&
      this.findChild(item, (d) => d.id === selectedId);
    if (selected) {
      await tree.select(selected);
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
