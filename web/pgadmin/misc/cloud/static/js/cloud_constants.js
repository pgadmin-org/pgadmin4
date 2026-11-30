/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

export const CLOUD_PROVIDERS = {
  AZURE: 'azure',
  AWS: 'aws',
  GOOGLE: 'google',
  STARFLEET: 'starfleet',
};

export const CLOUD_PROVIDERS_LABELS = {
  AZURE: 'Azure Database',
  AWS: 'Amazon RDS',
  GOOGLE: 'Google Cloud SQL',
  STARFLEET: 'pgEdge Starfleet',
};

// The group a new cloud server starts in: the group the wizard was opened
// from, unless that group is shown only because it holds another user's
// shared servers, as a server cannot be added to it.
export function ownServerGroupId(nodeInfo) {
  const group = nodeInfo?.['server_group'];
  return group && !group.is_shared ? group._id : undefined;
}
