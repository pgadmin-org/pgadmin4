/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import pgAdmin from 'sources/pgadmin';
import { showManualUpdateNotice } from '../../../pgadmin/static/js/helpers/manualUpdateNotice';

describe('showManualUpdateNotice', () => {
  it('shows the versions and the download link as plain text', () => {
    const warningText = jest.fn();
    pgAdmin.Browser = { ...pgAdmin.Browser, notifier: { warningText } };

    showManualUpdateNotice({
      current_version: '9.21',
      upgrade_version: '9.22',
      product_name: 'pgAdmin 4',
      download_url: 'https://www.pgadmin.org/download/',
    });

    expect(warningText).toHaveBeenCalledTimes(1);
    const [message, hideDuration] = warningText.mock.calls[0];
    expect(message).toContain('version 9.21 of pgAdmin 4, however the current version is 9.22.');
    expect(message).toContain('https://www.pgadmin.org/download/');
    expect(hideDuration).toBeNull();
  });
});
