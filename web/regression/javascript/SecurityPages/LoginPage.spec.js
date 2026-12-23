/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////



import { fireEvent, render } from '@testing-library/react';
import Theme from '../../../pgadmin/static/js/Theme';
import LoginPage from '../../../pgadmin/static/js/SecurityPages/LoginPage';

describe('LoginPage', ()=>{


  let ctrlMount = (props)=>{
    return render(<Theme>
      <LoginPage {...props}/>
    </Theme>);
  };

  it('internal', ()=>{
    const ctrl = ctrlMount({
      userLanguage: 'en',
      langOptions: [{
        label: 'English',
        value: 'en',
      }],
      forgotPassUrl: '/forgot/url',
      csrfToken: 'some-token',
      loginUrl: '/login/url',
      authSources: ['internal'],
      authSourcesEnum: {
        OAUTH2: 'oauth2',
        KERBEROS: 'kerberos'
      },
      oauth2Config: [],
      loginBanner: 'login banner'
    });
    expect(ctrl.container.querySelector('form').getAttribute('action')).toBe('/login/url');
    expect(ctrl.container.querySelector('input[name="email"]')).not.toBeNull();
    expect(ctrl.container.querySelector('input[name="password"]')).not.toBeNull();
    expect(ctrl.container.querySelector('a[href="/forgot/url"]')).not.toBeNull();
  });

  it('internal without password recovery', ()=>{
    const ctrl = ctrlMount({
      userLanguage: 'en',
      langOptions: [{
        label: 'English',
        value: 'en',
      }],
      forgotPassUrl: null,
      csrfToken: 'some-token',
      loginUrl: '/login/url',
      authSources: ['internal'],
      authSourcesEnum: {
        OAUTH2: 'oauth2',
        KERBEROS: 'kerberos'
      },
      oauth2Config: [],
      loginBanner: ''
    });
    expect(ctrl.container.querySelector('input[name="password"]')).not.toBeNull();
    expect(ctrl.container.querySelector('a')).toBeNull();
  });

  it('oauth2', ()=>{
    const ctrl = ctrlMount({
      userLanguage: 'en',
      langOptions: [{
        label: 'English',
        value: 'en',
      }],
      forgotPassUrl: '/forgot/url',
      csrfToken: 'some-token',
      loginUrl: '/login/url',
      authSources: ['internal', 'oauth2'],
      authSourcesEnum: {
        OAUTH2: 'oauth2',
        KERBEROS: 'kerberos'
      },
      oauth2Config: [{
        OAUTH2_NAME: 'github',
        OAUTH2_BUTTON_COLOR: '#fff',
        OAUTH2_ICON: 'fa-github',
        OAUTH2_DISPLAY_NAME: 'Github'
      }],
      loginBanner: ''
    });
    expect(ctrl.container.querySelector('form').getAttribute('action')).toBe('/login/url');
    expect(ctrl.container.querySelector('input[name="email"]')).not.toBeNull();
    expect(ctrl.container.querySelector('input[name="password"]')).not.toBeNull();
    expect(ctrl.container.querySelector('button[name="oauth2_button"]')).toHaveValue('github');
  });
  const languageProps = {
    userLanguage: 'en',
    langOptions: [{label: 'English', value: 'en'}, {label: 'French', value: 'fr'}],
    forgotPassUrl: null,
    csrfToken: 'some-token',
    loginUrl: '/login/url',
    authSources: ['internal', 'oauth2'],
    authSourcesEnum: {OAUTH2: 'oauth2', KERBEROS: 'kerberos'},
    oauth2Config: [{OAUTH2_NAME: 'github', OAUTH2_DISPLAY_NAME: 'Github'}],
    loginBanner: ''
  };

  // The page cannot know the saved language, so an untouched box must
  // not post the one it opened in and overwrite it.
  it('posts no language until one is picked', ()=>{
    const ctrl = ctrlMount(languageProps);
    const form = ctrl.container.querySelector('form');
    expect(new FormData(form).get('language')).toBeNull();

    fireEvent.change(form.querySelector('select'), {target: {value: 'fr'}});
    expect(new FormData(form).get('language')).toBe('fr');
  });

  // After a failed login the page comes back with the language picked
  // before, which must still be posted.
  it('posts a language picked before a failed login', ()=>{
    const ctrl = ctrlMount({...languageProps, userLanguage: 'fr', languagePicked: true});
    expect(new FormData(ctrl.container.querySelector('form')).get('language')).toBe('fr');
  });
});
