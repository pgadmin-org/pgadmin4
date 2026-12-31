/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

export function resolveSearchTarget(tree, item, node, unsupportedNodes, lastDatabasePath) {
  if(!tree) return;

  const current = tree.getTreeNodeHierarchy(item);
  if(current?.database || node?._type === 'database') {
    if(unsupportedNodes?.includes(node?._type)) return;
    return current?.server && current.database?.allowConn ? current : undefined;
  }

  if(!lastDatabasePath) return;
  const remembered = tree.getTreeNodeHierarchy(tree.findNode(lastDatabasePath));
  if(remembered?.server?.connected && remembered.database?.connected && remembered.database.allowConn) {
    return remembered;
  }
}
