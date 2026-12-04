/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act } from '@testing-library/react';

jest.mock('../../../pgadmin/static/js/clipboard', () => ({
  clearClipboard: jest.fn(),
}));
jest.mock('../../../pgadmin/static/js/SecurityPages/LoginPage',
  () => function LoginPage() { return <div/>; });
jest.mock('../../../pgadmin/static/js/SecurityPages/ForgotPasswordPage',
  () => function ForgotPasswordPage() { return <div/>; });
jest.mock('../../../pgadmin/static/js/SecurityPages/PasswordResetPage',
  () => function PasswordResetPage() { return <div/>; });
jest.mock('../../../pgadmin/static/js/SecurityPages/MfaRegisterPage',
  () => function MfaRegisterPage() { return <div/>; });
jest.mock('../../../pgadmin/static/js/SecurityPages/MfaValidatePage',
  () => function MfaValidatePage() { return <div/>; });

import { clearClipboard } from '../../../pgadmin/static/js/clipboard';
import '../../../pgadmin/static/js/SecurityPages/index';

describe('SecurityPages renderSecurityPage', ()=>{

  beforeEach(()=>{
    clearClipboard.mockClear();
    document.body.innerHTML = '<div id="root"></div>';
  });

  it('clears the clipboard before rendering, whatever brought the user ' +
    'here (logout, session expiry or a fresh visit)', ()=>{
    act(()=>{
      window.renderSecurityPage('login_user', {}, {});
    });
    expect(clearClipboard).toHaveBeenCalledTimes(1);
  });

  it('still clears the clipboard for an unrecognised page name', ()=>{
    act(()=>{
      window.renderSecurityPage('nonexistent', {}, {});
    });
    expect(clearClipboard).toHaveBeenCalledTimes(1);
  });
});
