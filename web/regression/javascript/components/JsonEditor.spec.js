/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act, render, screen } from '@testing-library/react';
import { createJSONEditor } from 'vanilla-jsoneditor';
import JsonEditor from '../../../pgadmin/static/js/components/JsonEditor';

jest.mock('vanilla-jsoneditor', ()=>({createJSONEditor: jest.fn()}));

describe('JsonEditor', ()=>{
  const editor = {set: jest.fn(), focus: jest.fn(), destroy: jest.fn(), get: jest.fn(()=>({}))};

  beforeEach(()=>{
    jest.clearAllMocks();
    createJSONEditor.mockReturnValue(editor);
  });

  it('creates the editor with the value once its library is loaded', async ()=>{
    const { unmount } = render(<JsonEditor value='{"a": 1}' options={{}} />);
    await act(async ()=>{/* let the library load */});
    expect(createJSONEditor).toHaveBeenCalledTimes(1);
    expect(editor.set).toHaveBeenCalledWith({text: '{"a": 1}'});

    unmount();
    expect(editor.destroy).toHaveBeenCalledTimes(1);
  });

  it('does not create the editor if it is closed before that', async ()=>{
    const { unmount } = render(<JsonEditor value='{}' options={{}} />);
    unmount();
    await act(async ()=>{/* let the library load */});
    expect(createJSONEditor).not.toHaveBeenCalled();
  });

  it('says so when its library cannot be loaded', async ()=>{
    // Last in this file: it replaces the mock of the library for good.
    jest.resetModules();
    jest.doMock('vanilla-jsoneditor', ()=>{ throw new Error('ChunkLoadError'); });
    render(<JsonEditor value='{}' options={{}} />);
    expect(await screen.findByText('Failed to load the JSON editor.')).toBeInTheDocument();
  });
});
