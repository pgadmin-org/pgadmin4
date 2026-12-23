/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { ItemType } from 'react-aspen';
import { FileTreeX } from '../../../../pgadmin/static/js/components/PgTree/FileTreeX';

describe('FileTreeX tree item click handling', ()=>{
  let fileTree;
  let labelTarget;
  let toggleTarget;
  let directory;

  const clickEvent = (target, detail)=>({ target, detail });

  beforeEach(()=>{
    fileTree = new FileTreeX({ model: {} });
    fileTree.setActiveFile = jest.fn().mockResolvedValue();
    fileTree.toggleDirectory = jest.fn().mockResolvedValue();
    directory = { type: 'directory' };
    labelTarget = document.createElement('span');
    toggleTarget = document.createElement('i');
    toggleTarget.classList.add('directory-toggle');
  });

  it('selects a directory immediately on a single click on its label', async ()=>{
    const clickPromise = fileTree.handleItemClicked(clickEvent(labelTarget, 1), directory, ItemType.Directory);

    expect(fileTree.setActiveFile).toHaveBeenCalledWith(directory);
    expect(fileTree.toggleDirectory).not.toHaveBeenCalled();
    await clickPromise;
  });

  it('selects and toggles a directory on a single click on its toggle', async ()=>{
    await fileTree.handleItemClicked(clickEvent(toggleTarget, 1), directory, ItemType.Directory);

    expect(fileTree.setActiveFile).toHaveBeenCalledWith(directory);
    expect(fileTree.toggleDirectory).toHaveBeenCalledWith(directory);
  });

  it('toggles a directory on the second click of a double click on its label', async ()=>{
    await fileTree.handleItemClicked(clickEvent(labelTarget, 1), directory, ItemType.Directory);
    expect(fileTree.toggleDirectory).not.toHaveBeenCalled();

    await fileTree.handleItemClicked(clickEvent(labelTarget, 2), directory, ItemType.Directory);
    expect(fileTree.toggleDirectory).toHaveBeenCalledTimes(1);
  });

  it('does not toggle another directory when a second click follows a click on a different directory', async ()=>{
    const otherDirectory = { type: 'directory', expanded: false };

    await fileTree.handleItemClicked(clickEvent(labelTarget, 1), directory, ItemType.Directory);
    await fileTree.handleItemClicked(clickEvent(labelTarget, 2), otherDirectory, ItemType.Directory);

    expect(fileTree.toggleDirectory).not.toHaveBeenCalled();
  });

  it('toggles a directory only once on a double click on its toggle', async ()=>{
    await fileTree.handleItemClicked(clickEvent(toggleTarget, 1), directory, ItemType.Directory);
    await fileTree.handleItemClicked(clickEvent(toggleTarget, 2), directory, ItemType.Directory);

    expect(fileTree.toggleDirectory).toHaveBeenCalledTimes(1);
  });

  it('does not toggle a directory again when it was expanded between the clicks', async ()=>{
    directory.expanded = false;
    await fileTree.handleItemClicked(clickEvent(labelTarget, 1), directory, ItemType.Directory);
    directory.expanded = true;

    await fileTree.handleItemClicked(clickEvent(labelTarget, 2), directory, ItemType.Directory);

    expect(fileTree.toggleDirectory).not.toHaveBeenCalled();
  });

  it('does not toggle a directory while its connection is in progress', async ()=>{
    directory.expanded = false;
    directory._metadata = { data: { is_connecting: false } };
    fileTree.setActiveFile = jest.fn(async ()=>{
      directory._metadata.data.is_connecting = true;
    });

    await fileTree.handleItemClicked(clickEvent(toggleTarget, 1), directory, ItemType.Directory);
    await fileTree.handleItemClicked(clickEvent(labelTarget, 1), directory, ItemType.Directory);
    await fileTree.handleItemClicked(clickEvent(labelTarget, 2), directory, ItemType.Directory);

    expect(fileTree.setActiveFile).toHaveBeenCalled();
    expect(fileTree.toggleDirectory).not.toHaveBeenCalled();
  });

  it('does not toggle a file on a double click', async ()=>{
    const file = { type: 'file' };
    const fileTarget = document.createElement('span');

    await fileTree.handleItemClicked(clickEvent(fileTarget, 1), file, ItemType.File);
    await fileTree.handleItemClicked(clickEvent(fileTarget, 2), file, ItemType.File);

    expect(fileTree.setActiveFile).toHaveBeenCalledWith(file);
    expect(fileTree.toggleDirectory).not.toHaveBeenCalled();
  });

  it('selects but does not toggle a directory for a keyboard/Enter event on its entry', async ()=>{
    await fileTree.handleItemClicked(clickEvent(labelTarget, 0), directory, ItemType.Directory);

    expect(fileTree.setActiveFile).toHaveBeenCalledWith(directory);
    expect(fileTree.toggleDirectory).not.toHaveBeenCalled();
  });
});
