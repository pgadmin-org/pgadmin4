/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { getUpgradeCheckParams } from '../../../pgadmin/static/js/helpers/upgradeCheckParams';

describe('getUpgradeCheckParams', () => {
  afterEach(() => {
    delete window.electronUI;
  });

  it('asks only for the update check outside the desktop app', async () => {
    expect(await getUpgradeCheckParams(true)).toBe('?trigger_update_check=true');
  });

  it('leaves auto-update alone when the runtime has not disabled it (Apple Silicon macOS, Windows)', async () => {
    window.electronUI = { isAutoUpdateDisabled: jest.fn().mockResolvedValue(false) };
    expect(await getUpgradeCheckParams(false)).toBe('?trigger_update_check=false');
    expect(window.electronUI.isAutoUpdateDisabled).toHaveBeenCalledTimes(1);
  });

  it('asks the server not to offer auto-update when the runtime has disabled it (Intel macOS)', async () => {
    window.electronUI = { isAutoUpdateDisabled: jest.fn().mockResolvedValue(true) };
    expect(await getUpgradeCheckParams(true))
      .toBe('?trigger_update_check=true&auto_update_disabled=true');
  });

  it('leaves auto-update alone when the runtime cannot be asked', async () => {
    window.electronUI = { isAutoUpdateDisabled: jest.fn().mockRejectedValue(new Error('no handler')) };
    expect(await getUpgradeCheckParams(false)).toBe('?trigger_update_check=false');
    // The failure is logged; clear it so the global no-console.error check passes.
    expect(console.error).toHaveBeenCalledTimes(1);
    console.error.mockClear();
  });
});
