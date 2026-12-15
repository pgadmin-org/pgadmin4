/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { render } from '@testing-library/react';
import LayoutIframeTab from '../../../pgadmin/static/js/helpers/Layout/LayoutIframeTab';
import { getToolTabParams } from '../../../pgadmin/static/js/ToolView';

describe('LayoutIframeTab', () => {
  let portalContainer;
  let tabHost;

  beforeEach(() => {
    portalContainer = document.createElement('div');
    portalContainer.id = 'layout-portal';
    document.body.appendChild(portalContainer);

    tabHost = document.createElement('div');
    tabHost.id = 'frm_sqleditor_101';
    document.body.appendChild(tabHost);
  });

  afterEach(() => {
    portalContainer.remove();
    tabHost.remove();
  });

  it('renders a named iframe directly with src when no POST form children are used', () => {
    render(
      <LayoutIframeTab target="frm_sqleditor_101" src="/sqleditor/panel/101" />,
      { container: tabHost }
    );

    const iframe = portalContainer.querySelector('iframe#frm_sqleditor_101');
    expect(iframe).not.toBeNull();
    expect(iframe.getAttribute('name')).toBe('frm_sqleditor_101');
    expect(iframe.getAttribute('src')).toBe('/sqleditor/panel/101');
  });

  it('targets POST tool forms at an initial about:blank iframe without srcdoc and unmounts cleanly', () => {
    let submittedTarget = null;
    let iframeExistedAtSubmit = false;

    const submitSpy = jest
      .spyOn(window.HTMLFormElement.prototype, 'submit')
      .mockImplementation(function () {
        submittedTarget = this.getAttribute('target');
        const targetIframe = portalContainer.querySelector(`iframe[name="${submittedTarget}"]`);
        iframeExistedAtSubmit = Boolean(targetIframe);
      });

    const tabParams = getToolTabParams(
      'frm_sqleditor_101',
      '/sqleditor/panel/101?is_query_tool=true',
      { title: 'postgres@localhost', query_url: '' },
      { title: 'postgres@localhost' }
    );

    const { rerender, unmount } = render(tabParams.content, { container: tabHost });

    const iframe = portalContainer.querySelector('iframe#frm_sqleditor_101');
    const form = portalContainer.querySelector('form#tool-form-frm_sqleditor_101');
    expect(iframe).not.toBeNull();
    expect(form).not.toBeNull();
    expect(iframe.hasAttribute('src')).toBe(false);
    expect(iframe.hasAttribute('srcdoc')).toBe(false);
    expect(iframeExistedAtSubmit).toBe(true);
    expect(submittedTarget).toBe('frm_sqleditor_101');
    expect(form.getAttribute('action')).toBe('/sqleditor/panel/101?is_query_tool=true');
    expect(form.getAttribute('method')).toBe('post');
    expect(submitSpy).toHaveBeenCalledTimes(1);

    const rerenderTabParams = getToolTabParams(
      'frm_sqleditor_101',
      '/sqleditor/panel/101?is_query_tool=true',
      { title: 'postgres@localhost', query_url: '' },
      { title: 'postgres@localhost' }
    );
    rerender(rerenderTabParams.content);
    expect(submitSpy).toHaveBeenCalledTimes(1);

    unmount();
    expect(portalContainer.querySelector('iframe#frm_sqleditor_101')).toBeNull();

    submitSpy.mockRestore();
  });

  it('isolates form IDs and targets when parent and spawned child Query Tool tabs are mounted together', () => {
    const childHost = document.createElement('div');
    childHost.id = 'frm_sqleditor_102';
    document.body.appendChild(childHost);

    const submittedTargets = [];
    const submitSpy = jest
      .spyOn(window.HTMLFormElement.prototype, 'submit')
      .mockImplementation(function () {
        submittedTargets.push(this.getAttribute('target'));
      });

    const parentParams = getToolTabParams(
      'frm_sqleditor_101',
      '/sqleditor/panel/101?is_query_tool=true',
      { title: 'parent' },
      { title: 'parent' }
    );
    const childParams = getToolTabParams(
      'frm_sqleditor_102',
      '/sqleditor/panel/102?is_query_tool=true',
      { title: 'child' },
      { title: 'child' }
    );

    render(parentParams.content, { container: tabHost });
    render(childParams.content, { container: childHost });

    expect(submittedTargets).toEqual(['frm_sqleditor_101', 'frm_sqleditor_102']);
    expect(portalContainer.querySelector('#tool-form-frm_sqleditor_101')).not.toBeNull();
    expect(portalContainer.querySelector('#tool-form-frm_sqleditor_102')).not.toBeNull();

    submitSpy.mockRestore();
    childHost.remove();
  });
});
