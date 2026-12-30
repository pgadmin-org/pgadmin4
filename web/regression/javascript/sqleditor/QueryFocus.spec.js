/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

jest.mock('sources/url_for', () => ({
  __esModule: true,
  default: jest.fn(() => '/mock/url'),
}));

// Avoid pulling in everything QueryToolComponent imports.
jest.mock('../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx', () => {
  const React = require('react');
  return {
    QueryToolContext: React.createContext(null),
    QueryToolEventsContext: React.createContext(null),
  };
});

jest.mock('../../../pgadmin/preferences/static/js/store', () => ({
  __esModule: true,
  default: jest.fn(() => ({
    getPreferencesForModule: jest.fn(() => ({})),
    setPreference: jest.fn(),
  })),
}));

jest.mock('../../../pgadmin/settings/static/ApplicationStateProvider', () => ({
  useApplicationState: () => ({
    saveToolData: jest.fn(),
    isSaveToolDataEnabled: jest.fn(() => false),
  }),
}));

import { render } from '@testing-library/react';
import { withTheme } from '../fake_theme';
import EventBus from '../../../pgadmin/static/js/helpers/EventBus';
import Query from '../../../pgadmin/tools/sqleditor/static/js/components/sections/Query';
import {
  QueryToolContext, QueryToolEventsContext,
} from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { LayoutDockerContext } from '../../../pgadmin/static/js/helpers/Layout';

describe('Query: focus of the SQL editor', ()=>{
  const ThemedQuery = withTheme(Query);
  const eventBus = new EventBus(), docker = {eventBus: new EventBus(), find: ()=>null};
  const getQuery = (ctx)=>(
    <QueryToolContext.Provider value={{params: {trans_id: 1, is_query_tool: true}, preferences: {sqleditor: {}, editor: {}}, ...ctx}}>
      <QueryToolEventsContext.Provider value={eventBus}>
        <LayoutDockerContext.Provider value={docker}>
          <ThemedQuery onTextSelect={()=>{/* noop */}} setQtStatePartial={()=>{/* noop */}} />
        </LayoutDockerContext.Provider>
      </QueryToolEventsContext.Provider>
    </QueryToolContext.Provider>
  );

  let editor, rerender;

  beforeEach(()=>{
    let container;
    ({ container, rerender } = render(getQuery({editor_disabled: true})));
    editor = container.querySelector('.cm-content');
  });

  it('is set as soon as the editor is enabled', ()=>{
    expect(editor).not.toHaveFocus();
    rerender(getQuery({editor_disabled: false}));
    expect(editor).toHaveFocus();
  });

  it('is left where the user has put it in the meantime', ()=>{
    const parent = jest.spyOn(window, 'parent', 'get').mockReturnValue({document: {activeElement: document.body}});
    const scratchPad = document.body.appendChild(document.createElement('textarea'));
    scratchPad.focus();
    rerender(getQuery({editor_disabled: false}));
    expect(scratchPad).toHaveFocus();
    scratchPad.remove();
    parent.mockRestore();
  });

  describe('with the focus elsewhere in the main window', ()=>{
    let parent;
    const setMainFocus = (tag, offsetWidth)=>{
      const activeElement = document.createElement(tag);
      Object.defineProperty(activeElement, 'offsetWidth', {value: offsetWidth});
      parent = jest.spyOn(window, 'parent', 'get').mockReturnValue({document: {activeElement}});
      return activeElement;
    };

    afterEach(()=>parent.mockRestore());

    it.each(['input', 'iframe'])('is left in a visible %s', (tag)=>{
      setMainFocus(tag, 100);
      rerender(getQuery({editor_disabled: false}));
      expect(editor).not.toHaveFocus();
    });

    it('is taken from the tool in a tab that is now behind this one', ()=>{
      setMainFocus('iframe', 0);
      rerender(getQuery({editor_disabled: false}));
      expect(editor).toHaveFocus();
    });

    it('is set if it is in this tool, but not in one of its panels', ()=>{
      const frame = jest.spyOn(window, 'frameElement', 'get').mockReturnValue(setMainFocus('iframe', 100));
      rerender(getQuery({editor_disabled: false}));
      expect(editor).toHaveFocus();
      frame.mockRestore();
    });
  });

  it('is not set in a tab behind another one', ()=>{
    const width = jest.replaceProperty(window, 'innerWidth', 0);
    rerender(getQuery({editor_disabled: false}));
    expect(editor).not.toHaveFocus();
    width.restore();
  });
});
