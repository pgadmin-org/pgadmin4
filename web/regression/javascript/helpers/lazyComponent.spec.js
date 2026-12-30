/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { render, screen } from '@testing-library/react';
import { withTheme } from '../fake_theme';
import lazyComponent from '../../../pgadmin/static/js/helpers/lazyComponent';

describe('lazyComponent', ()=>{
  it('loads the component when it is first rendered', async ()=>{
    const load = jest.fn(()=>Promise.resolve({default: ({name})=><p>Hello {name}</p>}));
    const Themed = withTheme(lazyComponent(load));
    expect(load).not.toHaveBeenCalled();

    render(<Themed name='pgAdmin' />);
    expect(screen.getByText('Loading...')).toBeInTheDocument();
    expect(await screen.findByText('Hello pgAdmin')).toBeInTheDocument();
    expect(load).toHaveBeenCalledTimes(1);
  });

  it('keeps the rest of the page when the component cannot be loaded', async ()=>{
    console.error.mockImplementation(()=>{/* React reports the caught error */});
    const Themed = withTheme(lazyComponent(()=>Promise.reject(new Error('ChunkLoadError'))));

    render(<><p>SQL editor</p><Themed /></>);
    expect(await screen.findByText('Something went wrong.')).toBeInTheDocument();
    expect(screen.getByText('SQL editor')).toBeInTheDocument();
    console.error.mockReset();
  });
});
