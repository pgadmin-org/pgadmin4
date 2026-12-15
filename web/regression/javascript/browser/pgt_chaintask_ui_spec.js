/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { getNodePgtChainTaskSchema } from '../../../pgadmin/browser/server_groups/servers/pg_timetable/tasks/static/js/pgt_chaintask.ui';

const fieldIds = (schema) => schema.baseFields.map((field) => field.id);

describe('pgTimeTable task Enabled? switch', () => {
  it('is hidden when timetable.task.live is not available', () => {
    const schema = getNodePgtChainTaskSchema({ has_task_live: false });

    expect(fieldIds(schema)).not.toContain('live');
  });

  it('is hidden when the availability flag is not provided', () => {
    expect(fieldIds(getNodePgtChainTaskSchema())).not.toContain('live');
  });

  it('is shown when timetable.task.live is available', () => {
    const schema = getNodePgtChainTaskSchema({ has_task_live: true });

    expect(fieldIds(schema)).toContain('live');
    expect(schema.baseFields.find((field) => field.id === 'live').type)
      .toBe('switch');
  });
});
