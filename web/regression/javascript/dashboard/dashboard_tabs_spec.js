/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import translations from 'translations';
import { withTheme } from '../fake_theme';
import usePreferences from '../../../pgadmin/preferences/static/js/store';
import {
  Dashboard,
  DASHBOARD_TAB_VALUES,
  getVisibleMainTabs,
} from '../../../pgadmin/dashboard/static/js/Dashboard';

const mockApi = jest.fn();
const mockAlertText = jest.fn();

jest.mock('sources/url_for', () => (endpoint) => endpoint);
jest.mock('sources/api_instance', () => ({
  __esModule: true,
  default: () => mockApi,
  parseApiError: (e) => e?.message || '',
}));

jest.mock('../../../pgadmin/static/js/PgAdminProvider', () => ({
  usePgAdmin: () => ({
    Browser: {
      notifier: {
        alertText: mockAlertText,
        confirm: jest.fn(),
        success: jest.fn(),
        error: jest.fn(),
      },
    },
  }),
}));

jest.mock('../../../pgadmin/dashboard/static/js/Graphs', () => ({
  __esModule: true,
  default: () => <div data-testid="dashboard-graphs" />,
}));

jest.mock('../../../pgadmin/dashboard/static/js/Replication', () => ({
  __esModule: true,
  default: () => <div data-testid="dashboard-replication" />,
}));

jest.mock('../../../pgadmin/dashboard/static/js/SystemStats/Summary', () => ({
  __esModule: true,
  default: () => <div data-testid="dashboard-summary" />,
}));

jest.mock('../../../pgadmin/dashboard/static/js/SystemStats/CpuDetails', () => ({
  __esModule: true,
  default: () => <div data-testid="dashboard-cpu" />,
}));

jest.mock('../../../pgadmin/dashboard/static/js/SystemStats/Memory', () => ({
  __esModule: true,
  default: () => <div data-testid="dashboard-memory" />,
}));

jest.mock('../../../pgadmin/dashboard/static/js/SystemStats/Storage', () => ({
  __esModule: true,
  default: () => <div data-testid="dashboard-storage" />,
}));

jest.mock('sources/components/PgTable', () => ({
  __esModule: true,
  default: ({ data }) => <div data-testid="pg-table">{data[0]?.setting}</div>,
}));

jest.mock('sources/components/FormComponents', () => ({
  ...jest.requireActual('sources/components/FormComponents'),
  FormInputToggle: () => null,
  FormInputSwitch: () => null,
}));

jest.mock('../../../pgadmin/static/js/components/ReactCodeMirror', () => ({
  __esModule: true,
  default: () => <div data-testid="code-mirror" />,
}));

const LOCALE_CASES = [
  [
    'English (default)',
    {},
    {
      activity: 'Activity',
      state: 'State',
      configuration: 'Configuration',
      logs: 'Logs',
      system: 'System',
      replication: 'Replication',
    },
  ],
  [
    'Traditional Chinese (zh_Hant_TW)',
    {
      Activity: '活動',
      State: '狀態',
      Configuration: '設定',
      Logs: '記錄',
      System: '系統',
      Replication: '複寫',
    },
    {
      activity: '活動',
      state: '狀態',
      configuration: '設定',
      logs: '記錄',
      system: '系統',
      replication: '複寫',
    },
  ],
  [
    'Japanese (ja)',
    {
      Activity: '稼働状況',
      State: '状態',
      Configuration: '設定',
      Logs: 'ログ',
      System: 'システム',
      Replication: 'レプリケーション',
    },
    {
      activity: '稼働状況',
      state: '状態',
      configuration: '設定',
      logs: 'ログ',
      system: 'システム',
      replication: 'レプリケーション',
    },
  ],
];

const PREF_COMBINATIONS = [
  {
    name: 'show_graphs=true, show_activity=true',
    show_graphs: true,
    show_activity: true,
    expectedIds: ['activity', 'state', 'configuration', 'logs', 'system'],
    expectedValues: [
      DASHBOARD_TAB_VALUES.ACTIVITY,
      DASHBOARD_TAB_VALUES.STATE,
      DASHBOARD_TAB_VALUES.CONFIGURATION,
      DASHBOARD_TAB_VALUES.LOGS,
      DASHBOARD_TAB_VALUES.SYSTEM,
    ],
    activeId: 'activity',
    expectsGraphs: true,
  },
  {
    name: 'show_graphs=true, show_activity=false',
    show_graphs: true,
    show_activity: false,
    expectedIds: ['activity', 'configuration', 'logs', 'system'],
    expectedValues: [
      DASHBOARD_TAB_VALUES.ACTIVITY,
      DASHBOARD_TAB_VALUES.CONFIGURATION,
      DASHBOARD_TAB_VALUES.LOGS,
      DASHBOARD_TAB_VALUES.SYSTEM,
    ],
    activeId: 'activity',
    expectsGraphs: true,
  },
  {
    name: 'show_graphs=false, show_activity=true',
    show_graphs: false,
    show_activity: true,
    expectedIds: ['state', 'configuration', 'logs', 'system'],
    expectedValues: [
      DASHBOARD_TAB_VALUES.STATE,
      DASHBOARD_TAB_VALUES.CONFIGURATION,
      DASHBOARD_TAB_VALUES.LOGS,
      DASHBOARD_TAB_VALUES.SYSTEM,
    ],
    activeId: 'state',
    expectsGraphs: false,
  },
  {
    name: 'show_graphs=false, show_activity=false',
    show_graphs: false,
    show_activity: false,
    expectedIds: ['configuration', 'logs', 'system'],
    expectedValues: [
      DASHBOARD_TAB_VALUES.CONFIGURATION,
      DASHBOARD_TAB_VALUES.LOGS,
      DASHBOARD_TAB_VALUES.SYSTEM,
    ],
    activeId: 'configuration',
    expectsGraphs: false,
  },
];

function resetTranslations() {
  Object.keys(translations).forEach((key) => {
    delete translations[key];
  });
}

describe('Dashboard main tab visibility across locales and preferences', () => {
  const ThemedDashboard = withTheme(Dashboard);

  beforeEach(() => {
    mockApi.mockResolvedValue({ data: [] });
  });

  afterEach(() => {
    cleanup();
    mockApi.mockReset();
    mockAlertText.mockClear();
    resetTranslations();
    usePreferences.setState({ data: {} });
  });

  describe.each(LOCALE_CASES)('%s', (_localeName, localeMap, labels) => {
    beforeEach(() => {
      resetTranslations();
      Object.assign(translations, localeMap);
    });

    it.each(PREF_COMBINATIONS)(
      'getVisibleMainTabs returns expected fixed-index tabs when $name',
      ({ show_graphs, show_activity, expectedIds, expectedValues }) => {
        const tabs = getVisibleMainTabs({ show_graphs, show_activity }, false);

        expect(tabs.map((t) => t.id)).toEqual(expectedIds);
        expect(tabs.map((t) => t.value)).toEqual(expectedValues);
        expect(tabs.map((t) => t.label)).toEqual(
          expectedIds.map((id) => labels[id])
        );
      }
    );

    it('includes Replication tab with fixed value 5 when server has replication', () => {
      const tabs = getVisibleMainTabs(
        { show_graphs: false, show_activity: false },
        true
      );

      expect(tabs.map((t) => t.id)).toEqual([
        'configuration',
        'logs',
        'system',
        'replication',
      ]);
      expect(tabs.map((t) => t.value)).toEqual([
        DASHBOARD_TAB_VALUES.CONFIGURATION,
        DASHBOARD_TAB_VALUES.LOGS,
        DASHBOARD_TAB_VALUES.SYSTEM,
        DASHBOARD_TAB_VALUES.REPLICATION,
      ]);
      expect(tabs[tabs.length - 1].label).toBe(labels.replication);
    });

    it.each(PREF_COMBINATIONS)(
      'renders <Dashboard /> tabs and active panel accurately when $name',
      async ({ show_graphs, show_activity, expectedIds, activeId, expectsGraphs }) => {
        usePreferences.setState({
          data: [
            { module: 'dashboards', name: 'show_graphs', value: show_graphs },
            { module: 'dashboards', name: 'show_activity', value: show_activity },
          ],
        });

        await act(async () => {
          render(
            <ThemedDashboard
              treeNodeInfo={{
                server: { _id: 1, connected: true, version: 160000, db: 'postgres' },
              }}
              nodeData={{ _id: 1 }}
              isActive={true}
            />
          );
        });

        const renderedTabs = screen.getAllByRole('tab');
        expect(renderedTabs.map((el) => el.textContent)).toEqual(
          expectedIds.map((id) => labels[id])
        );

        const activeTabEl = screen.getByRole('tab', {
          name: labels[activeId],
          selected: true,
        });
        expect(activeTabEl).toBeInTheDocument();

        if (expectsGraphs) {
          expect(screen.getByTestId('dashboard-graphs')).toBeVisible();
        } else {
          expect(screen.queryByTestId('dashboard-graphs')).not.toBeInTheDocument();
        }

        if (activeId === 'state') {
          expect(screen.getByText('Sessions')).toBeVisible();
        } else if (show_activity) {
          expect(screen.getByText('Sessions')).not.toBeVisible();
        } else {
          expect(screen.queryByText('Sessions')).not.toBeInTheDocument();
        }

        if (activeId === 'configuration') {
          const visibleTables = screen
            .getAllByTestId('pg-table')
            .filter((el) => !el.closest('[hidden]'));
          expect(visibleTables).toHaveLength(1);
        }
      }
    );

    it('switches to Configuration panel accurately when Activity tab is hidden', async () => {
      usePreferences.setState({
        data: [
          { module: 'dashboards', name: 'show_graphs', value: false },
          { module: 'dashboards', name: 'show_activity', value: true },
        ],
      });

      await act(async () => {
        render(
          <ThemedDashboard
            treeNodeInfo={{
              server: { _id: 1, connected: true, version: 160000, db: 'postgres' },
            }}
            nodeData={{ _id: 1 }}
            isActive={true}
          />
        );
      });

      const configTab = screen.getByRole('tab', { name: labels.configuration });
      const stateTab = screen.getByRole('tab', { name: labels.state });
      expect(stateTab).toHaveAttribute('aria-selected', 'true');
      expect(configTab).toHaveAttribute('aria-selected', 'false');
      expect(screen.getByText('Sessions')).toBeVisible();

      await act(async () => {
        fireEvent.click(configTab);
      });

      expect(stateTab).toHaveAttribute('aria-selected', 'false');
      expect(configTab).toHaveAttribute('aria-selected', 'true');
      expect(screen.getByText('Sessions')).not.toBeVisible();
      const visibleTables = screen
        .getAllByTestId('pg-table')
        .filter((el) => !el.closest('[hidden]'));
      expect(visibleTables).toHaveLength(1);
    });

    it('falls back to the first visible tab when preferences change live', async () => {
      usePreferences.setState({
        data: [
          { module: 'dashboards', name: 'show_graphs', value: true },
          { module: 'dashboards', name: 'show_activity', value: true },
        ],
      });

      await act(async () => {
        render(
          <ThemedDashboard
            treeNodeInfo={{
              server: { _id: 1, connected: true, version: 160000, db: 'postgres' },
            }}
            nodeData={{ _id: 1 }}
            isActive={true}
          />
        );
      });

      expect(
        screen.getByRole('tab', { name: labels.activity, selected: true })
      ).toBeInTheDocument();
      expect(screen.getByTestId('dashboard-graphs')).toBeVisible();

      await act(async () => {
        usePreferences.setState({
          data: [
            { module: 'dashboards', name: 'show_graphs', value: false },
            { module: 'dashboards', name: 'show_activity', value: true },
          ],
        });
      });

      expect(
        screen.queryByRole('tab', { name: labels.activity })
      ).not.toBeInTheDocument();
      expect(
        screen.getByRole('tab', { name: labels.state, selected: true })
      ).toBeInTheDocument();
      expect(screen.getByText('Sessions')).toBeVisible();

      await act(async () => {
        usePreferences.setState({
          data: [
            { module: 'dashboards', name: 'show_graphs', value: false },
            { module: 'dashboards', name: 'show_activity', value: false },
          ],
        });
      });

      expect(
        screen.queryByRole('tab', { name: labels.state })
      ).not.toBeInTheDocument();
      expect(
        screen.getByRole('tab', { name: labels.configuration, selected: true })
      ).toBeInTheDocument();
      const visibleTables = screen
        .getAllByTestId('pg-table')
        .filter((el) => !el.closest('[hidden]'));
      expect(visibleTables).toHaveLength(1);
    });

    it.each([
      ['show_graphs=true', true, 'activity'],
      ['show_graphs=false', false, 'state'],
    ])(
      'falls back to a visible tab when leaving Replication tab with %s',
      async (_desc, showGraphs, expectedFallbackId) => {
        usePreferences.setState({
          data: [
            { module: 'dashboards', name: 'show_graphs', value: showGraphs },
            { module: 'dashboards', name: 'show_activity', value: true },
          ],
        });

        let rerender;
        await act(async () => {
          ({ rerender } = render(
            <ThemedDashboard
              treeNodeInfo={{
                server: {
                  _id: 1,
                  connected: true,
                  version: 160000,
                  db: 'postgres',
                  replication_type: 'primary',
                },
              }}
              nodeData={{ _id: 1 }}
              isActive={true}
            />
          ));
        });

        const replicationTab = screen.getByRole('tab', {
          name: labels.replication,
        });
        await act(async () => {
          fireEvent.click(replicationTab);
        });
        expect(replicationTab).toHaveAttribute('aria-selected', 'true');
        expect(screen.getByTestId('dashboard-replication')).toBeVisible();

        await act(async () => {
          rerender(
            <ThemedDashboard
              treeNodeInfo={{
                server: {
                  _id: 2,
                  connected: true,
                  version: 160000,
                  db: 'postgres',
                },
              }}
              nodeData={{ _id: 2 }}
              isActive={true}
            />
          );
        });

        expect(
          screen.queryByRole('tab', { name: labels.replication })
        ).not.toBeInTheDocument();
        expect(
          screen.getByRole('tab', {
            name: labels[expectedFallbackId],
            selected: true,
          })
        ).toBeInTheDocument();
      }
    );
  });

  it.each(['success', 'failure'])(
    'ignores a late State request %s after falling back to Configuration',
    async (outcome) => {
      const setShowState = (value) => usePreferences.setState({
        data: [
          { module: 'dashboards', name: 'show_graphs', value: false },
          { module: 'dashboards', name: 'show_activity', value },
        ],
      });
      let finishState;
      mockApi.mockImplementation(({ url }) => {
        if (url === 'dashboard.activity/1') {
          return new Promise((resolve, reject) => {
            finishState = () => outcome === 'success'
              ? resolve({ data: [{ activity: [{ pid: 123 }] }] })
              : reject(new Error('Late State failure'));
          });
        }
        if (url === 'dashboard.config') {
          return Promise.resolve({ data: [{ name: 'port', setting: '5432' }] });
        }
        throw new Error(`Unexpected request: ${url}`);
      });

      setShowState(true);
      render(
        <ThemedDashboard
          treeNodeInfo={{ server: { _id: 1, connected: true, version: 160000, db: 'postgres' } }}
          node={jest.fn()}
          nodeData={{ _id: 1 }}
          isActive={true}
        />
      );
      expect(screen.getByRole('tab', { name: 'State', selected: true })).toBeVisible();

      await act(async () => { setShowState(false); });
      expect(screen.getByRole('tab', { name: 'Configuration', selected: true })).toBeVisible();
      expect(screen.getByText('5432')).toBeVisible();

      await act(async () => { finishState(); });
      expect(screen.getByText('5432')).toBeVisible();
      expect(mockAlertText).not.toHaveBeenCalled();
    }
  );

  it('hides Activity and State tabs when preferences are undefined', () => {
    const tabs = getVisibleMainTabs(undefined, false);
    expect(tabs.map((t) => t.id)).toEqual(['configuration', 'logs', 'system']);
    expect(tabs.map((t) => t.value)).toEqual([
      DASHBOARD_TAB_VALUES.CONFIGURATION,
      DASHBOARD_TAB_VALUES.LOGS,
      DASHBOARD_TAB_VALUES.SYSTEM,
    ]);
  });
});
