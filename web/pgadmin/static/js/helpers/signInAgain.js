/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import url_for from 'sources/url_for';

// "Sign in again": the identity provider needs the user to renew their
// pgAdmin login (multi-factor authentication, a Conditional Access policy,
// consent or an expired login) before a token can be had for a server. The
// renewal runs in a pop-up through the same OAuth2 provider.
//
// Call it from a click, or the browser may block the pop-up. onDone is
// called once the pop-up has reached pgAdmin's "renewed" page, or has been
// closed. Returns a function that stops waiting, or null when the pop-up
// was blocked.
export function openSignInAgain(onDone) {
  const popup = window.open(url_for('oauth2.renew'), 'pgadmin_sign_in_again',
    'width=550,height=650,resizable=yes,scrollbars=yes');
  if(!popup) {
    return null;
  }

  // The pop-up ends on a page of pgAdmin once the login is renewed. While
  // it is at the identity provider its location is of another origin, and
  // cannot be read.
  const isRenewed = () => {
    try {
      return popup.location.pathname.endsWith('/oauth2/renewed');
    } catch {
      return false;
    }
  };
  const timer = setInterval(()=>{
    if(!popup.closed && !isRenewed()) return;
    clearInterval(timer);
    if(!popup.closed) popup.close();
    onDone();
  }, 500);
  return ()=>clearInterval(timer);
}
