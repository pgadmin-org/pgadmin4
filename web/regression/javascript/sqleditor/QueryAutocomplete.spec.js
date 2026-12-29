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

import { EditorState, EditorSelection } from '@codemirror/state';
import { sql } from '@codemirror/lang-sql';
import { startCompletion, acceptCompletion } from '@codemirror/autocomplete';
import PgSQL from 'sources/components/ReactCodeMirror/extensions/dialect';
import CustomEditorView from 'sources/components/ReactCodeMirror/CustomEditorView';
import { autoCompleteCompartment } from 'sources/components/ReactCodeMirror/extensions/extraStates';
import {
  registerAutocomplete, AUTOCOMPLETE_DEBOUNCE_MS,
} from '../../../pgadmin/tools/sqleditor/static/js/components/sections/Query';

// A stand-in for the CodeMirror CompletionContext: it only has the parts that
// the completion source uses.
function fakeContext({explicit = false, doc = 'SEL', head, wordFrom} = {}) {
  const listeners = {};
  const cursor = head ?? doc.length;
  const from = wordFrom ?? 0;
  return {
    explicit,
    state: {
      doc: {toString: () => doc},
      sliceDoc: (from, to) => doc.slice(from, to),
      selection: {main: {head: cursor}},
    },
    matchBefore: () => ({from, text: doc.slice(from, cursor)}),
    addEventListener: jest.fn((type, cb) => { listeners[type] = cb; }),
    abort: () => listeners.abort?.(),
  };
}

// Registers the source on a fake editor and returns it, as the editor would call it.
function setup(api) {
  const editor = {registerAutocomplete: jest.fn()};
  registerAutocomplete(editor, api, 1);
  return editor.registerAutocomplete.mock.calls[0][0];
}

const apiReturning = (result) => ({
  post: jest.fn(() => Promise.resolve({data: {data: {result}}})),
});

// An api whose requests never finish unless they are aborted.
const pendingApi = () => ({
  post: jest.fn((url, body, config) => new Promise((_, reject) => {
    config?.signal?.addEventListener('abort', () => reject(new Error('canceled')));
  })),
});

// An api whose requests are answered by hand, in the order they were sent.
const deferredApi = () => {
  const resolvers = [];
  return {
    resolvers,
    post: jest.fn(() => new Promise((resolve) => {
      resolvers.push((result) => resolve({data: {data: {result}}}));
    })),
  };
};

describe('Query autocomplete source', () => {
  it('asks CodeMirror to debounce typing by AUTOCOMPLETE_DEBOUNCE_MS', () => {
    const editor = {registerAutocomplete: jest.fn()};
    registerAutocomplete(editor, apiReturning({}), 1);
    expect(editor.registerAutocomplete).toHaveBeenCalledWith(
      expect.any(Function), {activateOnTypingDelay: AUTOCOMPLETE_DEBOUNCE_MS}
    );
  });

  it('returns the suggestions from the server', async () => {
    const api = apiReturning({select: {object_type: 'keyword'}});
    const onAvailable = jest.fn();

    const res = await setup(api)(fakeContext(), onAvailable);
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(res.options).toEqual([{label: 'select', type: 'keyword', apply: expect.any(Function)}]);
    expect(onAvailable).toHaveBeenCalled();
  });

  it('cancels the request in flight when the query is aborted', async () => {
    const api = pendingApi();
    const ctx = fakeContext();
    const promise = setup(api)(ctx, jest.fn());
    const signal = api.post.mock.calls[0][2]?.signal;
    expect(signal?.aborted).toBe(false);

    ctx.abort();
    expect(signal?.aborted).toBe(true);
    await expect(promise).resolves.toBeNull();
  });

  it('still reports a server error that was not caused by an abort', async () => {
    const api = {post: jest.fn(() => Promise.reject(new Error('boom')))};
    const onAvailable = jest.fn();

    const promise = setup(api)(fakeContext({explicit: true}), onAvailable);
    await expect(promise).rejects.toThrow('boom');
    expect(onAvailable).toHaveBeenCalled();
  });

  it('does not ask CodeMirror to abort the query when the document changes', () => {
    // Aborting on every keystroke would let a new request start on the next
    // pause while the server is still busy with the previous one.
    const ctx = fakeContext({explicit: true});
    setup(apiReturning({}))(ctx, jest.fn());
    expect(ctx.addEventListener).toHaveBeenCalledWith('abort', expect.any(Function));
  });

  it('reuses the result when the cursor is at the end of the document', async () => {
    const api = apiReturning({demo_table: {object_type: 'table'}});
    const doc = 'SELECT dem';
    const wordFrom = doc.indexOf('dem');
    const head = doc.length;

    const res = await setup(api)(fakeContext({doc, head, wordFrom}), jest.fn());
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(res.validFor('dem', wordFrom)).toBe(true);
    expect(res.validFor('demo', wordFrom)).toBe(true);
  });

  it('reuses the result when there is text after the cursor', async () => {
    // Reproduce #10819: "SELECT  FROM demo_table;" with the cursor after
    // "SELECT " and "dem" typed, so trailing SQL follows the word.
    const api = apiReturning({demo_table: {object_type: 'table'}});
    const doc = 'SELECT dem FROM demo_table;';
    const wordFrom = doc.indexOf('dem');
    const head = wordFrom + 'dem'.length;

    const res = await setup(api)(fakeContext({doc, head, wordFrom}), jest.fn());
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(res.validFor('dem', wordFrom)).toBe(true);
    // Later keystrokes that extend the original word should keep the result.
    expect(res.validFor('demo', wordFrom)).toBe(true);
  });

  it('does not reuse the result when the typed text no longer extends the original word', async () => {
    const api = apiReturning({demo_table: {object_type: 'table'}});
    const doc = 'SELECT dem FROM demo_table;';
    const wordFrom = doc.indexOf('dem');
    const head = wordFrom + 'dem'.length;

    const res = await setup(api)(fakeContext({doc, head, wordFrom}), jest.fn());
    expect(res.validFor('oth', wordFrom)).toBe(false);
  });
});

// The same source wired into a real editor, to check when CodeMirror
// actually sends requests.
describe('Query autocomplete in the editor', () => {
  let view;

  function createEditor(api, withSql = true) {
    const extensions = [
      autoCompleteCompartment.of([]),
      EditorState.allowMultipleSelections.of(true),
    ];
    if (withSql) {
      extensions.push(sql({dialect: PgSQL}));
    }
    view = new CustomEditorView({
      state: EditorState.create({extensions}),
      parent: document.body,
    });
    // jsdom has no layout; the loading indicator only needs a position.
    view.coordsAtPos = () => ({top: 0, bottom: 0, left: 0, right: 0});
    registerAutocomplete(view, api, 1);
  }

  const type = (text) => {
    const pos = view.state.selection.main.head;
    view.dispatch({
      changes: {from: pos, insert: text},
      selection: {anchor: pos + text.length},
      userEvent: 'input.type',
    });
  };

  beforeEach(() => jest.useFakeTimers());
  afterEach(() => {
    view?.destroy();
    view = null;
    jest.useRealTimers();
  });

  it('waits until typing pauses for the debounce delay', () => {
    const api = pendingApi();
    createEditor(api);

    for (const ch of 'select') {
      type(ch);
      jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS - 50);
    }
    expect(api.post).not.toHaveBeenCalled();

    jest.advanceTimersByTime(50);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('answers Ctrl+Space right away', () => {
    const api = pendingApi();
    createEditor(api);

    startCompletion(view);
    jest.advanceTimersByTime(100);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('answers Ctrl+Space pressed while a typing delay is pending', () => {
    const api = pendingApi();
    createEditor(api);

    type('s');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS / 2);
    expect(api.post).not.toHaveBeenCalled();

    startCompletion(view);
    jest.advanceTimersByTime(100);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('keeps the request in flight whilst typing continues after an explicit request', () => {
    const api = pendingApi();
    createEditor(api);

    type('s');
    startCompletion(view);
    jest.advanceTimersByTime(100);
    expect(api.post).toHaveBeenCalledTimes(1);
    const firstSignal = api.post.mock.calls[0][2].signal;

    // Keep typing while that request is still pending: it is not cancelled
    // and no second request is sent, however long the pauses are.
    for (const ch of 'elect') {
      type(ch);
      jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS + 100);
    }
    expect(firstSignal.aborted).toBe(false);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('sends one request whilst a slow server is still working, however long the user types', () => {
    const api = pendingApi();
    createEditor(api);

    for (const ch of 'selectfromwhere') {
      type(ch);
      jest.advanceTimersByTime(400);
    }
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('cancels the request in the browser when the cursor moves away', () => {
    const api = pendingApi();
    createEditor(api);

    type('s');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);
    const signal = api.post.mock.calls[0][2].signal;
    expect(signal.aborted).toBe(false);

    view.dispatch({selection: {anchor: 0}});
    expect(signal.aborted).toBe(true);
  });

  it('asks again when typing crosses a token boundary before the response arrives', async () => {
    const api = deferredApi();
    createEditor(api);

    // The request starts for "p" ...
    type('select * from p');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    // ... and the user types on to "public." while it is still running.
    for (const ch of 'ublic.') {
      type(ch);
      jest.advanceTimersByTime(20);
    }
    expect(api.post).toHaveBeenCalledTimes(1);

    // The answer for "p" must not be reused for "public.": the suggestions
    // for the schema's tables have to be requested.
    api.resolvers[0]({pg_class: {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(2);
  });

  it('reuses the response whilst typing continues within the same identifier', async () => {
    const api = deferredApi();
    createEditor(api);

    type('select * from p');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    for (const ch of 'g_c') {
      type(ch);
      jest.advanceTimersByTime(20);
    }

    api.resolvers[0]({pg_class: {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('keeps a $ typed before the response arrives as part of the identifier', async () => {
    const api = deferredApi();
    createEditor(api);

    type('select * from p');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    // PostgreSQL allows $ inside an identifier, so "p$" is still one word.
    type('$');
    jest.advanceTimersByTime(20);

    api.resolvers[0]({'p$table': {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    acceptCompletion(view);
    expect(view.state.doc.toString()).toBe('select * from p$table');
  });

  it('reuses the response when text follows the cursor', async () => {
    const api = deferredApi();
    createEditor(api);

    // Something else follows the cursor, as in most real scripts.
    view.dispatch({changes: {from: 0, insert: '\nselect 1;'}});
    view.dispatch({selection: {anchor: 0}});
    type('select * from p');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    for (const ch of 'g_c') {
      type(ch);
      jest.advanceTimersByTime(20);
    }

    api.resolvers[0]({pg_class: {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  it('does not duplicate the opening quote when completing a quoted identifier', async () => {
    const api = deferredApi();
    createEditor(api);

    type('SELECT * FROM "Traffic"."Car');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    api.resolvers[0]({'"CarGroupRun"': {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);

    acceptCompletion(view);
    expect(view.state.doc.toString()).toBe('SELECT * FROM "Traffic"."CarGroupRun"');
  });

  it('completes a quoted identifier after a typed quote with an empty word', async () => {
    const api = deferredApi();
    createEditor(api);

    type('SELECT * FROM "Traffic"."');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    api.resolvers[0]({'"CarGroupRun"': {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);

    acceptCompletion(view);
    expect(view.state.doc.toString()).toBe('SELECT * FROM "Traffic"."CarGroupRun"');
  });

  it('does not duplicate the closing quote when completing inside quotes', async () => {
    const api = deferredApi();
    createEditor(api);

    const doc = 'SELECT * FROM "Traffic"."Car"';
    view.dispatch({
      changes: {from: 0, insert: doc},
      selection: {anchor: doc.length - 1},
    });
    startCompletion(view);
    jest.advanceTimersByTime(100);
    expect(api.post).toHaveBeenCalledTimes(1);

    api.resolvers[0]({'"CarGroupRun"': {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);

    acceptCompletion(view);
    expect(view.state.doc.toString()).toBe('SELECT * FROM "Traffic"."CarGroupRun"');
    expect(view.state.selection.main.head).toBe(view.state.doc.length);
  });

  it.each([
    ['SQL grammar', true],
    ['plain editor mode', false],
  ])(
    'replaces the closing quote when completing a quoted function name (%s)',
    async (_mode, withSql) => {
      const api = deferredApi();
      createEditor(api, withSql);

      const doc = 'SELECT * FROM "My"';
      view.dispatch({
        changes: {from: 0, insert: doc},
        selection: {anchor: doc.length - 1},
      });
      startCompletion(view);
      jest.advanceTimersByTime(100);
      expect(api.post).toHaveBeenCalledTimes(1);

      api.resolvers[0]({'"MyFunc"()': {object_type: 'function'}});
      await Promise.resolve();
      await Promise.resolve();
      jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);

      acceptCompletion(view);
      expect(view.state.doc.toString()).toBe('SELECT * FROM "MyFunc"()');
      expect(view.state.selection.main.head).toBe(view.state.doc.length);
    }
  );

  it('handles an opening quote without a SQL syntax tree (plain editor mode)', async () => {
    const api = deferredApi();
    createEditor(api, false);

    type('SELECT * FROM "Traffic"."Car');
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);
    expect(api.post).toHaveBeenCalledTimes(1);

    api.resolvers[0]({'"CarGroupRun"': {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);

    acceptCompletion(view);
    expect(view.state.doc.toString()).toBe('SELECT * FROM "Traffic"."CarGroupRun"');
  });

  it('trims the opening quote for multiple unfinished quoted identifiers', async () => {
    const api = deferredApi();
    createEditor(api);

    const doc = 'SELECT "Car;\nSELECT "Car;';
    const firstEnd = doc.indexOf('"Car;') + '"Car'.length;
    const secondEnd = doc.indexOf('"Car;', firstEnd) + '"Car'.length;
    view.dispatch({
      changes: {from: 0, insert: doc},
      selection: EditorSelection.create([
        EditorSelection.cursor(firstEnd),
        EditorSelection.cursor(secondEnd),
      ]),
    });
    startCompletion(view);
    jest.advanceTimersByTime(100);
    expect(api.post).toHaveBeenCalledTimes(1);

    api.resolvers[0]({'"CarGroupRun"': {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);

    acceptCompletion(view);
    expect(view.state.doc.toString()).toBe(
      'SELECT "CarGroupRun";\nSELECT "CarGroupRun";'
    );
  });

  it('handles existing quotes separately for each selection range', async () => {
    const api = deferredApi();
    createEditor(api);

    const doc = 'SELECT * FROM "Traffic"."Car;\nSELECT * FROM Traffic.Car;';
    const quotedEnd = doc.indexOf('"Car;') + '"Car'.length;
    const unquotedEnd = doc.indexOf('Traffic.Car') + 'Traffic.Car'.length;
    view.dispatch({
      changes: {from: 0, insert: doc},
      selection: EditorSelection.create([
        EditorSelection.cursor(quotedEnd),
        EditorSelection.cursor(unquotedEnd),
      ]),
    });
    startCompletion(view);
    jest.advanceTimersByTime(100);
    expect(api.post).toHaveBeenCalledTimes(1);

    api.resolvers[0]({'"CarGroupRun"': {object_type: 'table'}});
    await Promise.resolve();
    await Promise.resolve();
    jest.advanceTimersByTime(AUTOCOMPLETE_DEBOUNCE_MS);

    acceptCompletion(view);
    expect(view.state.doc.toString()).toBe(
      'SELECT * FROM "Traffic"."CarGroupRun";\n' +
      'SELECT * FROM Traffic."CarGroupRun";'
    );
  });
});
