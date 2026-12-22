/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { render, screen, fireEvent, act } from '@testing-library/react';
import { withTheme } from '../fake_theme';
import Layout, { LayoutDocker } from '../../../pgadmin/static/js/helpers/Layout';
import getApiInstance from '../../../pgadmin/static/js/api_instance';
import { ApplicationStateProvider } from '../../../pgadmin/settings/static/ApplicationStateProvider';

jest.mock('../../../pgadmin/static/js/api_instance');

describe('ScratchPad Reopen & LayoutDocker dock positioning', () => {
  const makeQueryToolLayout = () => ({
    dockbox: {
      mode: 'vertical',
      children: [
        {
          mode: 'horizontal',
          children: [
            {
              tabs: [
                LayoutDocker.getPanel({ id: 'id-query', title: 'Query' }),
                LayoutDocker.getPanel({ id: 'id-history', title: 'Query History' }),
              ],
            },
            {
              size: 75,
              maximizable: true,
              tabs: [
                LayoutDocker.getPanel({
                  id: 'id-scratch',
                  title: 'Scratch Pad',
                  closable: true,
                  content: <textarea />,
                }),
              ],
            },
          ],
        },
        {
          mode: 'horizontal',
          children: [
            {
              tabs: [
                LayoutDocker.getPanel({ id: 'id-data-output', title: 'Data Output' }),
                LayoutDocker.getPanel({ id: 'id-messages', title: 'Messages' }),
              ],
            },
          ],
        },
      ],
    },
  });
  const ThemedLayout = withTheme(Layout);

  let dockerInstance, postMock;
  const renderLayout = (props = {}) => {
    render(
      <ApplicationStateProvider>
        <ThemedLayout
          defaultLayout={makeQueryToolLayout()}
          layoutId="SQLEditor/Layout"
          resetToTabPanel="id-messages"
          getLayoutInstance={(obj) => {
            dockerInstance = obj;
          }}
          {...props}
        />
      </ApplicationStateProvider>
    );
  };

  const reopenFromMenu = async (rightClickText) => {
    fireEvent.contextMenu(screen.getByText(rightClickText));
    fireEvent.click(await screen.findByText('Add Panel'));
    const item = await screen.findByText('Scratch Pad', { selector: '[role="menuitem"]' });
    act(() => {
      fireEvent.click(item);
    });
  };

  beforeEach(() => {
    postMock = jest.fn().mockResolvedValue({ data: {} });
    getApiInstance.mockReturnValue({
      post: postMock,
      get: jest.fn().mockResolvedValue({ data: {} }),
    });
  });

  describe('findDefaultDockPosition', () => {
    it('docks Scratch Pad to the right of the panel holding the open Query tab', () => {
      renderLayout();
      act(() => {
        dockerInstance.close('id-scratch');
      });
      expect(dockerInstance.findDefaultDockPosition('id-scratch')).toEqual({
        refTabId: 'id-query',
        direction: 'right',
      });
    });

    it('uses the middle of the group when an open sibling shares the tab group', () => {
      renderLayout();
      act(() => {
        dockerInstance.close('id-scratch');
      });
      expect(dockerInstance.findSiblingTab('id-history', (id) => dockerInstance.isTabOpen(id)))
        .toBe('id-query');
    });

    it('returns null when no related tab is open', () => {
      renderLayout();
      expect(dockerInstance.findDefaultDockPosition('unknown-tab')).toBeNull();
    });
  });

  describe('Add Panel menu', () => {
    it('is not shown unless allowAddPanel is set', async () => {
      renderLayout();
      act(() => {
        dockerInstance.close('id-scratch');
      });
      fireEvent.contextMenu(screen.getByText('Query'));
      await screen.findByText('Close All');
      expect(screen.queryByText('Add Panel')).toBeNull();
    });

    it('reopens the Scratch Pad in its own pane to the right of Query, keeping size and maximizable', async () => {
      renderLayout({ allowAddPanel: true });
      act(() => {
        dockerInstance.close('id-scratch');
      });
      expect(dockerInstance.isTabOpen('id-scratch')).toBe(false);
      postMock.mockClear();

      await reopenFromMenu('Query');

      expect(dockerInstance.isTabOpen('id-scratch')).toBe(true);
      const queryPanel = dockerInstance.find('id-query').parent;
      const scratchPanel = dockerInstance.find('id-scratch').parent;
      // Query group is untouched, Scratch Pad is not merged into it
      expect(queryPanel.tabs.map((t) => t.id)).toEqual(['id-query', 'id-history']);
      expect(scratchPanel.tabs.map((t) => t.id)).toEqual(['id-scratch']);
      // Both panes sit side by side, with the Scratch Pad on the right
      expect(scratchPanel.parent).toBe(queryPanel.parent);
      const siblings = scratchPanel.parent.children;
      expect(siblings.indexOf(scratchPanel)).toBeGreaterThan(siblings.indexOf(queryPanel));
      expect(scratchPanel.maximizable).toBe(true);
      expect(scratchPanel.size).toBe(75);
      expect(queryPanel.size).toBe(200);
      expect(document.querySelector(`[data-dockid="${scratchPanel.id}"]`).style.flex).toContain('75px');
      expect(document.querySelector(`[data-dockid="${queryPanel.id}"]`).style.flex).toContain('200px');

      // Saved layout is posted once with the restored sizes (never the 200/200 intermediate)
      expect(postMock).toHaveBeenCalledTimes(1);
      const savedJson = JSON.parse(postMock.mock.calls[0][1].get('value'));
      const savedTopChildren = savedJson.dockbox.children[0].children;
      expect(savedTopChildren.map((p) => p.size)).toEqual([200, 75]);
    });

    it('restores original size and position when loaded from a saved layout with Scratch Pad closed', async () => {
      const savedWithoutScratch = JSON.stringify({
        dockbox: {
          mode: 'vertical',
          children: [
            {
              size: 200,
              tabs: [{ id: 'id-query' }, { id: 'id-history' }],
              activeId: 'id-query',
            },
            {
              size: 200,
              tabs: [{ id: 'id-data-output' }, { id: 'id-messages' }],
              activeId: 'id-data-output',
            },
          ],
        },
      });
      renderLayout({ allowAddPanel: true, savedLayout: savedWithoutScratch });
      expect(dockerInstance.isTabOpen('id-scratch')).toBe(false);

      await reopenFromMenu('Messages');

      const queryPanel = dockerInstance.find('id-query').parent;
      const scratchPanel = dockerInstance.find('id-scratch').parent;
      expect(scratchPanel.parent).toBe(queryPanel.parent);
      expect(scratchPanel.size).toBe(75);
      expect(queryPanel.size).toBe(200);
      expect(scratchPanel.maximizable).toBe(true);
    });

    it('supports closing and reopening the Scratch Pad repeatedly', async () => {
      renderLayout({ allowAddPanel: true });
      act(() => {
        dockerInstance.close('id-scratch');
      });
      await reopenFromMenu('Query');
      expect(dockerInstance.find('id-scratch').parent.size).toBe(75);

      act(() => {
        dockerInstance.close('id-scratch');
      });
      expect(dockerInstance.isTabOpen('id-scratch')).toBe(false);
      await reopenFromMenu('Query');

      const queryPanel = dockerInstance.find('id-query').parent;
      const scratchPanel = dockerInstance.find('id-scratch').parent;
      expect(scratchPanel.parent).toBe(queryPanel.parent);
      expect(scratchPanel.size).toBe(75);
      expect(queryPanel.size).toBe(200);
      expect(scratchPanel.maximizable).toBe(true);
    });

    it('joins the maximised panel instead of splitting it when Query is maximised', async () => {
      renderLayout({ allowAddPanel: true });
      await act(async () => {
        dockerInstance.close('id-scratch');
        dockerInstance.layoutObj.dockMove(dockerInstance.find('id-query').parent, null, 'maximize');
      });
      expect(dockerInstance.find('id-query').parent.parent.mode).toBe('maximize');

      await act(async () => {
        dockerInstance.reopenDefaultTab('id-scratch', 'id-messages');
      });
      expect(dockerInstance.find('id-scratch').parent).toBe(dockerInstance.find('id-query').parent);
    });

    it('restores Scratch Pad size without resetting an already same-axis sibling width', async () => {
      renderLayout({ allowAddPanel: true });
      await act(async () => {
        dockerInstance.close('id-scratch');
        // Split Query horizontally with a third pane so Query's parent stays horizontal
        dockerInstance.layoutObj.dockMove(
          LayoutDocker.getPanel({ id: 'id-extra', title: 'Extra', closable: true }),
          dockerInstance.find('id-query').parent,
          'left'
        );
        dockerInstance.find('id-query').parent.size = 320;
      });

      await act(async () => {
        dockerInstance.reopenDefaultTab('id-scratch', 'id-messages');
      });
      expect(dockerInstance.find('id-scratch').parent.size).toBe(75);
      expect(dockerInstance.find('id-query').parent.size).toBe(320);
    });

    it('falls back to the right-clicked tab group when no related tab is open', async () => {
      renderLayout({ allowAddPanel: true });
      await act(async () => {
        dockerInstance.close('id-scratch');
      });
      const posSpy = jest.spyOn(dockerInstance, 'findDefaultDockPosition').mockReturnValue(null);
      act(() => {
        dockerInstance.reopenDefaultTab('id-scratch', 'id-messages');
      });
      posSpy.mockRestore();
      expect(dockerInstance.find('id-scratch').parent.tabs.map((t) => t.id))
        .toEqual(['id-data-output', 'id-messages', 'id-scratch']);
    });

    it('does nothing for a tab that is already open', () => {
      renderLayout({ allowAddPanel: true });
      const dockMoveSpy = jest.spyOn(dockerInstance.layoutObj, 'dockMove');
      dockerInstance.reopenDefaultTab('id-scratch', 'id-messages');
      expect(dockMoveSpy).not.toHaveBeenCalled();
      dockMoveSpy.mockRestore();
    });
  });
});
