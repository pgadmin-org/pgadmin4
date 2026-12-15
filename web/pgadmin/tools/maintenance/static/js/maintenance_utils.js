/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// Build the object names sent to the maintenance job from the tree hierarchy
// of the selected node.
export function getMaintenanceExtraData(treeInfo) {
  let extraData = {};
  extraData['database'] = treeInfo.database._label;
  if(treeInfo?.schema) {
    extraData['schema'] = treeInfo.schema._label;
  }
  // A selected partition is filed under 'partition' with its parent table
  // under 'table', whilst a partition above the selected node (an index on a
  // partition, say) is filed under 'table'. Either way, the partition is the
  // target. It may live in a different schema from its parent, under whose
  // schema the tree lists it, so use its own schema.
  let table = treeInfo?.partition ?? treeInfo?.table;
  if(table) {
    extraData['table'] = table._label;
    if(table._type == 'partition' && table.schema_name) {
      extraData['schema'] = table.schema_name;
    }
  }
  if(treeInfo?.mview) {
    extraData['table'] = treeInfo.mview._label;
  }
  if(treeInfo?.primary_key) {
    extraData['primary_key'] = treeInfo.primary_key._label;
  }
  if(treeInfo?.unique_constraint) {
    extraData['unique_constraint'] = treeInfo.unique_constraint._label;
  }
  if(treeInfo?.index) {
    extraData['index'] = treeInfo.index._label;
  }
  extraData['save_btn_icon'] = 'done';
  return extraData;
}
