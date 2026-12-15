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

const mockSaveToolData = jest.fn();
const mockSaveToolDataEnabled = jest.fn();
jest.mock('../../../pgadmin/settings/static/ApplicationStateProvider', () => ({
  useApplicationState: () => ({
    saveToolData: mockSaveToolData,
    isSaveToolDataEnabled: mockSaveToolDataEnabled,
  }),
}));

import { render, act, fireEvent as fireDomEvent } from '@testing-library/react';
import '@testing-library/jest-dom';
import { isolateHistory } from '@codemirror/commands';
import { EditorView } from '@codemirror/view';
import { withTheme } from '../fake_theme';
import EventBus from '../../../pgadmin/static/js/helpers/EventBus';
import Query from '../../../pgadmin/tools/sqleditor/static/js/components/sections/Query';
import {
  QueryToolContext, QueryToolEventsContext,
} from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolComponent.jsx';
import { QUERY_TOOL_EVENTS } from '../../../pgadmin/tools/sqleditor/static/js/components/QueryToolConstants';
import { LayoutDockerContext } from '../../../pgadmin/static/js/helpers/Layout';

const ThemedQuery = withTheme(Query);

const flush = async () => {
  await act(async () => {
    await Promise.resolve();
    await Promise.resolve();
  });
};

describe('Query save during close', () => {
  let eventBus;
  let queryToolCtx;
  let showModal;
  let editorView;

  beforeEach(async () => {
    mockSaveToolData.mockReset();
    mockSaveToolDataEnabled.mockReset().mockReturnValue(false);
    showModal = jest.fn();
    queryToolCtx = {
      params: {trans_id: 1, is_query_tool: true},
      preferences: {
        sqleditor: {prompt_save_query_changes: true},
        editor: {},
      },
      editor_disabled: false,
      api: {post: jest.fn(() => Promise.resolve({data: {data: {result: {}}}}))},
      modal: {showModal},
      keepTabInCloseBatch: jest.fn(),
    };
    eventBus = new EventBus();
    const result = render(
      <QueryToolContext.Provider value={queryToolCtx}>
        <QueryToolEventsContext.Provider value={eventBus}>
          <LayoutDockerContext.Provider value={{eventBus: new EventBus(), find: () => null}}>
            <ThemedQuery onTextSelect={() => {/* noop */}} setQtStatePartial={() => {/* noop */}} />
          </LayoutDockerContext.Provider>
        </QueryToolEventsContext.Provider>
      </QueryToolContext.Provider>
    );
    editorView = EditorView.findFromDOM(result.container.querySelector('.cm-editor'));
    if (!editorView) {
      throw new Error('Query editor did not mount');
    }
    act(() => {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, 'SELECT 1;');
    });
    await flush();
  });

  const chooseSave = async () => {
    act(() => {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.WARN_SAVE_TEXT_CLOSE);
    });
    await flush();
    const renderDialog = showModal.mock.calls[0][1];
    const Prompt = withTheme(function Prompt() {
      return renderDialog(() => {/* close */});
    });
    const dialog = render(<Prompt />);
    await act(async () => {
      fireDomEvent.click(dialog.container.querySelector('[data-test="save"]'));
    });
    await flush();
  };

  it('keeps the tab when Save As is cancelled and does not close it on a later save', async () => {
    let onCancel;
    eventBus.registerListener(QUERY_TOOL_EVENTS.TRIGGER_SAVE_FILE, (_saveAs, cancel) => {
      onCancel = cancel;
    });
    const continued = jest.fn();
    eventBus.registerListener(QUERY_TOOL_EVENTS.WARN_TXN_CLOSE, continued);

    await chooseSave();
    expect(onCancel).toEqual(expect.any(Function));

    onCancel();
    onCancel();
    expect(queryToolCtx.keepTabInCloseBatch).toHaveBeenCalledTimes(1);

    act(() => {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, '/tmp/query.sql', true);
    });
    await flush();
    expect(continued).not.toHaveBeenCalled();
    expect(queryToolCtx.keepTabInCloseBatch).toHaveBeenCalledTimes(1);
  });

  it('continues closing after the query file is saved', async () => {
    const continued = jest.fn();
    eventBus.registerListener(QUERY_TOOL_EVENTS.WARN_TXN_CLOSE, continued);

    await chooseSave();
    act(() => {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, '/tmp/query.sql', true);
    });
    await flush();

    expect(continued).toHaveBeenCalledTimes(1);
    expect(queryToolCtx.keepTabInCloseBatch).not.toHaveBeenCalled();
  });

  it('keeps the tab when saving the query file fails', async () => {
    await chooseSave();
    act(() => {
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, null, false);
    });
    await flush();

    expect(queryToolCtx.keepTabInCloseBatch).toHaveBeenCalledTimes(1);
  });

  it('waits for an older autosave and persists the saved file before signaling completion', async () => {
    jest.useFakeTimers();
    try {
      mockSaveToolDataEnabled.mockReturnValue(true);
      let finishAutosave;
      let finishSavedState;
      mockSaveToolData
        .mockReturnValueOnce(new Promise((resolve) => { finishAutosave = resolve; }))
        .mockReturnValueOnce(new Promise((resolve) => { finishSavedState = resolve; }));
      const fileName = '/tmp/query.sql';
      const completed = jest.fn();
      eventBus.on(QUERY_TOOL_EVENTS.SAVE_FILE_DONE, completed);

      eventBus.fireEvent(QUERY_TOOL_EVENTS.LOAD_FILE_DONE, fileName, true);
      eventBus.fireEvent(QUERY_TOOL_EVENTS.TRIGGER_SAVE_QUERY_TOOL_DATA);
      await flush();
      await act(async () => { jest.advanceTimersByTime(500); });
      expect(mockSaveToolData).toHaveBeenNthCalledWith(
        1, 'sqleditor', expect.objectContaining({open_file_name: fileName, is_editor_dirty: true}),
        1, 'SELECT 1;',
      );

      eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, 'SELECT 2;');
      await flush();
      eventBus.fireEvent(QUERY_TOOL_EVENTS.SAVE_FILE, fileName);
      await flush();
      expect(queryToolCtx.api.post).not.toHaveBeenCalled();
      expect(completed).not.toHaveBeenCalled();

      finishAutosave();
      await flush();
      expect(queryToolCtx.api.post).toHaveBeenCalledWith('/mock/url', {
        file_name: fileName,
        file_content: 'SELECT 2;',
      });
      expect(mockSaveToolData).toHaveBeenNthCalledWith(
        2, 'sqleditor', expect.objectContaining({open_file_name: fileName, is_editor_dirty: false}),
        1, 'SELECT 2;',
      );
      expect(completed).not.toHaveBeenCalled();

      eventBus.fireEvent(QUERY_TOOL_EVENTS.EDITOR_SET_SQL, 'SELECT 3;');
      await flush();
      finishSavedState();
      await flush();
      expect(editorView.isDirty()).toBe(true);
      expect(completed).toHaveBeenCalledWith(fileName, true, true);
    } finally {
      jest.useRealTimers();
    }
  });

  it('persists the previous clean text when an undo during a save makes it dirty', async () => {
    jest.useFakeTimers();
    try {
      const fileName = '/tmp/query.sql';
      const previousQuery = 'SELECT 1;';
      const savedQuery = 'SELECT 2;';
      let finishFileWrite;
      queryToolCtx.api.post.mockReturnValueOnce(new Promise((resolve) => { finishFileWrite = resolve; }));
      mockSaveToolDataEnabled.mockReturnValue(true);

      eventBus.fireEvent(QUERY_TOOL_EVENTS.LOAD_FILE_DONE, fileName, true);
      await flush();
      editorView.markClean();
      act(() => {
        editorView.dispatch({
          changes: {from: 0, to: editorView.state.doc.length, insert: savedQuery},
          annotations: isolateHistory.of('full'),
        });
      });
      await flush();
      await act(async () => { jest.advanceTimersByTime(500); });
      expect(mockSaveToolData).toHaveBeenCalledTimes(1);

      eventBus.fireEvent(QUERY_TOOL_EVENTS.SAVE_FILE, fileName);
      await flush();
      expect(queryToolCtx.api.post).toHaveBeenCalledWith('/mock/url', {
        file_name: fileName,
        file_content: savedQuery,
      });
      act(() => { editorView.execCommand('undo'); });
      await flush();
      expect(editorView.getValue()).toBe(previousQuery);
      expect(editorView.isDirty()).toBe(false);

      finishFileWrite();
      await flush();
      expect(editorView.isDirty()).toBe(true);
      expect(mockSaveToolData).toHaveBeenLastCalledWith(
        'sqleditor', expect.objectContaining({open_file_name: fileName, is_editor_dirty: false}),
        1, savedQuery,
      );
      await act(async () => { jest.advanceTimersByTime(500); });
      expect(mockSaveToolData).toHaveBeenLastCalledWith(
        'sqleditor', expect.objectContaining({open_file_name: fileName, is_editor_dirty: true}),
        1, previousQuery,
      );
    } finally {
      jest.useRealTimers();
    }
  });
});
