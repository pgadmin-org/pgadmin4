/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import { act, render, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import axios from 'axios';
import MockAdapter from 'axios-mock-adapter';
import pgAdmin from 'sources/pgadmin';
import current_user from 'pgadmin.user_management.current_user';
import Theme from '../../../pgadmin/static/js/Theme';
import { TreeNode } from '../../../pgadmin/static/js/tree/tree_nodes';
import SearchObjects from '../../../pgadmin/tools/search_objects/static/js/SearchObjects';
import {resolveSearchTarget} from '../../../pgadmin/tools/search_objects/static/js/searchTarget';
import { TreeFake } from '../tree/tree_fake';
import usePreferences from '../../../pgadmin/preferences/static/js/store';

const nodeData = {server: {'_id' : 10}, database: {'_id': 123}};

describe('Search Objects database selection', ()=>{
  const remembered = {
    server: {_id: 10, connected: true},
    database: {_id: 123, connected: true, allowConn: true},
  };
  const current = {server: {_id: 11}, database: {_id: 124, allowConn: true}};
  const tree = {
    findNode: (path)=>path === 'saved' ? remembered : undefined,
    getTreeNodeHierarchy: (item)=>item,
  };
  const resolve = (item, node, path='saved')=>resolveSearchTarget(tree, item, node, ['server'], path);

  it('uses the current database or its child before the remembered database', ()=>{
    expect(resolve(current, {_type: 'database'})).toBe(current);
    expect(resolve(current, {_type: 'table'})).toBe(current);
  });

  it('uses the remembered database only when there is no selection and memory is enabled', ()=>{
    expect(resolve(undefined, undefined)).toBe(remembered);
    expect(resolve(undefined, undefined, null)).toBeUndefined();
    expect(resolve(undefined, undefined, 'removed')).toBeUndefined();
  });

  it.each(['server', 'coll-database', 'server_group', 'role'])('uses the remembered database outside a database on %s', (_type)=>{
    expect(resolve({server: remembered.server}, {_type})).toBe(remembered);
    expect(resolve({server: current.server}, {_type})).toBe(remembered);
    expect(resolve({}, {_type})).toBe(remembered);
    expect(resolve({server: remembered.server}, {_type}, null)).toBeUndefined();
  });

  it('keeps blocked and missing selected databases disabled', ()=>{
    expect(resolve({}, {_type: 'database'})).toBeUndefined();
    expect(resolve({server: current.server, database: {allowConn: false}}, {_type: 'database'})).toBeUndefined();
  });

  it.each(['server', 'database'])('rejects a disconnected remembered %s', (key)=>{
    const disconnected = {...remembered, [key]: {...remembered[key], connected: false}};
    expect(resolveSearchTarget({...tree, findNode: ()=>disconnected}, null, null, [], 'saved')).toBeUndefined();
  });
});

describe('SearchObjects', ()=>{
  let networkMock;

  beforeAll(()=>{
    networkMock = new MockAdapter(axios);
    networkMock.onGet('/search_objects/types/10/123').reply(200, {data: [{cast: 'Casts', function: 'Functions'}]});
    networkMock.onGet('/search_objects/search/10/123').reply(200, {data: [
      {
        'name': 'plpgsql',
        'type': 'extension',
        'type_label': 'Extensions',
        'path': ':extension.13315:/plpgsql',
        'show_node': true,
        'other_info': null,
        'catalog_level': 'N'
      },
      {
        'name': 'plpgsql_call_handler',
        'type': 'function',
        'type_label': 'Functions',
        'path': ':schema.11:/PostgreSQL Catalog (pg_catalog)/:function.13316:/plpgsql_call_handler',
        'show_node': true,
        'other_info': '',
        'catalog_level': 'D'
      },
      {
        'name': 'plpgsql_inline_handler',
        'type': 'function',
        'type_label': 'Functions',
        'path': ':schema.11:/PostgreSQL Catalog (pg_catalog)/:function.13317:/plpgsql_inline_handler',
        'show_node': true,
        'other_info': 'internal',
        'catalog_level': 'D'
      },
      {
        'name': 'plpgsql_validator',
        'type': 'function',
        'type_label': 'Functions',
        'path': ':schema.11:/PostgreSQL Catalog (pg_catalog)/:function.13318:/plpgsql_validator',
        'show_node': true,
        'other_info': 'oid',
        'catalog_level': 'D'
      },
      {
        'name': 'plpgsql',
        'type': 'language',
        'type_label': 'Languages',
        'path': ':language.13319:/plpgsql',
        'show_node': true,
        'other_info': null,
        'catalog_level': 'N'
      },
      {
        'name': 'plp, "odd"\nname',
        'type': 'extension',
        'type_label': 'Extensions',
        'path': ':extension.13320:/plp, "odd"\nname',
        'show_node': true,
        'other_info': null,
        'catalog_level': 'N'
      }
    ]});

    pgAdmin.Browser.tree = new TreeFake(pgAdmin.Browser);
  });

  afterAll(() => {
    networkMock.restore();
  });

  beforeEach(()=>{
    let serverTreeNode = pgAdmin.Browser.tree.addNewNode('level2.1', {
        _type: 'server',
        _id: 10,
        label: 'some-tree-label',
      }, [{id: 'level2.1'}]),
      databaseTreeNode = new TreeNode('database-tree-node', {
        _type: 'database',
        _id: 123,
        _label: 'some-database-label',
      }, [{id: 'database-tree-node'}]);
    pgAdmin.Browser.tree.addChild(serverTreeNode, databaseTreeNode);
  });

  describe('SearchObjects', ()=>{
    let ctrl;
    let ctrlMount = async ()=>{
      await act(async ()=>{
        ctrl = await render(
          <Theme>
            <SearchObjects nodeData={nodeData}/>
          </Theme>
        );
      });
      return render();
    };
    const user = userEvent.setup();

    it('search', async ()=>{
      await ctrlMount();
      await user.type(ctrl.container.querySelector('input'), 'plp');
      await user.click(ctrl.container.querySelector('button[data-test="search"]'), 'plp');
      expect(ctrl.container.querySelectorAll('[data-test="react-data-grid"]').length).toBe(1);
    });

    describe('default object type preference', ()=>{
      /* Its own servers and databases, so the types replies can differ */
      beforeAll(()=>{
        networkMock.onGet('/search_objects/types/11/124').reply(200, {data: {cast: 'Casts', function: 'Functions'}});
        networkMock.onGet('/search_objects/search/11/124').reply(200, {data: []});
        /* A server whose types never arrive */
        networkMock.onGet('/search_objects/types/12/125').reply(()=>new Promise(()=>{/* never settles */}));
        networkMock.onGet('/search_objects/search/12/125').reply(200, {data: []});
      });

      let prefSpy;
      const userId = current_user.id;
      const lastTypeKey = `pgadmin.search_objects.last_type:${userId}`;
      const lastSearchKey = `pgadmin.search_objects.last_search:${userId}`;

      afterEach(()=>{
        prefSpy?.mockRestore();
        Storage.prototype.getItem.mockRestore?.();
        Storage.prototype.setItem.mockRestore?.();
        current_user.id = userId;
        localStorage.removeItem(lastTypeKey);
        sessionStorage.removeItem(lastSearchKey);
      });

      const mountWithPref = async (defaultType, sid, did, remember)=>{
        prefSpy = jest.spyOn(usePreferences.getState(), 'getPreferencesForModule').mockImplementation((module)=>{
          if(module === 'browser') return {remember_last_selection: remember};
          if(module === 'search_objects') return {default_object_type: defaultType};
          return {};
        });
        networkMock.resetHistory();
        await act(async ()=>{
          ctrl = render(
            <Theme>
              <SearchObjects nodeData={{server: {'_id': sid}, database: {'_id': did}}}/>
            </Theme>
          );
        });
      };

      const searchWithPref = async (defaultType, sid=11, did=124, remember=false)=>{
        await mountWithPref(defaultType, sid, did, remember);
        await user.keyboard('plp{Enter}');
        /* The footer loses its full stop once the search has returned */
        await ctrl.findByText('0 matches found');
        return networkMock.history.get.find((r)=>r.url == `/search_objects/search/${sid}/${did}`).params.type;
      };

      it.each([
        ['cast', 'function', true, 'cast'],
        ['all', 'function', true, 'all'],
        ['synonym', 'function', true, 'function'],
        ['synonym', 'invalid', true, 'all'],
        ['cast', 'function', false, 'function'],
      ])('uses saved %s with default %s and memory %s correctly', async (saved, pref, remember, expected)=>{
        localStorage.setItem(lastTypeKey, saved);
        expect(await searchWithPref(pref, 11, 124, remember)).toBe(expected);
      });

      it.each([true, false])('remembers a selection on reopening only when enabled (%s)', async (remember)=>{
        await searchWithPref('function', 11, 124, remember);
        await user.click(await ctrl.findByText('Functions'));
        await user.click(await ctrl.findByText('Casts'));
        expect(localStorage.getItem(lastTypeKey)).toBe(remember ? 'cast' : null);
        ctrl.unmount();
        expect(await searchWithPref('function', 11, 124, remember)).toBe(remember ? 'cast' : 'function');
      });

      it.each([['new', 'new'], ['{ArrowLeft}new', 'newplp']])(
        'selects the last search on reopening and handles %s', async (keys, expected)=>{
          await searchWithPref('function', 11, 124, true);
          expect(sessionStorage.getItem(lastSearchKey)).toBe('plp');
          ctrl.unmount();
          await mountWithPref('function', 11, 124, true);
          const input = ctrl.getByRole('searchbox');
          expect(input.value).toBe('plp');
          expect([input.selectionStart, input.selectionEnd]).toEqual([0, 3]);
          await user.keyboard(keys);
          expect(input.value).toBe(expected);
        });

      it('isolates remembered selections by user and ignores unscoped values', async ()=>{
        localStorage.setItem('pgadmin.search_objects.last_type', 'cast');
        sessionStorage.setItem('pgadmin.search_objects.last_search', 'legacy');
        try {
          await searchWithPref('function', 11, 124, true);
          await user.click(await ctrl.findByText('Functions'));
          await user.click(await ctrl.findByText('Casts'));
          ctrl.unmount();
          current_user.id = 'another-user';
          await mountWithPref('function', 11, 124, true);
          expect(ctrl.getByRole('searchbox').value).toBe('');
          expect(await ctrl.findByText('Functions')).toBeTruthy();
          ctrl.unmount();
          current_user.id = userId;
          await mountWithPref('function', 11, 124, true);
          expect(ctrl.getByRole('searchbox').value).toBe('plp');
          expect(await ctrl.findByText('Casts')).toBeTruthy();
        } finally {
          localStorage.removeItem('pgadmin.search_objects.last_type');
          sessionStorage.removeItem('pgadmin.search_objects.last_search');
        }
      });

      it('ignores the remembered search when disabled', async ()=>{
        sessionStorage.setItem(lastSearchKey, 'previous');
        await mountWithPref('function', 11, 124, false);
        expect(ctrl.getByRole('searchbox').value).toBe('');
        await user.keyboard('plp{Enter}');
        expect(sessionStorage.getItem(lastSearchKey)).toBe('previous');
      });

      it('allows selection when storage is blocked', async ()=>{
        const blocked = ()=>{ throw new Error('Storage unavailable'); };
        jest.spyOn(Storage.prototype, 'getItem').mockImplementation(blocked);
        jest.spyOn(Storage.prototype, 'setItem').mockImplementation(blocked);
        expect(await searchWithPref('function', 11, 124, true)).toBe('function');
        await user.click(await ctrl.findByText('Functions'));
        await user.click(await ctrl.findByText('Casts'));
        expect(ctrl.getByText('Casts')).toBeTruthy();
      });

      it.each([
        ['is not set', undefined, 'all'],
        ['is supported by the server', 'function', 'function'],
        ['is not supported by the server', 'synonym', 'all'],
      ])('searches the right type when the preference %s', async (_desc, pref, expected)=>{
        expect(await searchWithPref(pref)).toBe(expected);
      });

      it('searches all types until the server has confirmed the type', async ()=>{
        expect(await searchWithPref('function', 12, 125)).toBe('all');
      });
    });

    it('search_on_enter', async ()=>{
      await ctrlMount();
      await user.type(ctrl.container.querySelector('input'), 'plp{Enter}');
      expect(ctrl.container.querySelectorAll('[data-test="react-data-grid"]').length).toBe(1);
    });

    it('copy_results_as_csv', async ()=>{
      /* Just enough node types for the result paths to be translated */
      const origNodes = pgAdmin.Browser.Nodes;
      pgAdmin.Browser.Nodes = {
        'coll-database': {type: 'coll-database', label: 'Databases'},
        'coll-extension': {type: 'coll-extension', label: 'Extensions'},
        'coll-function': {type: 'coll-function', label: 'Functions'},
        'coll-language': {type: 'coll-language', label: 'Languages'},
        'catalog': {type: 'catalog'},
      };
      try {
        /* userEvent.setup() installs its own clipboard stub on navigator */
        const writeText = jest.spyOn(navigator.clipboard, 'writeText');
        await ctrlMount();
        const copyBtn = ()=>ctrl.container.querySelector('button[data-test="copy-results"]');
        expect(copyBtn()).toBeDisabled();
        await user.type(ctrl.container.querySelector('input'), 'plp{Enter}');
        await waitFor(()=>expect(copyBtn()).toBeEnabled());
        await user.click(copyBtn());
        expect(writeText).toHaveBeenCalledWith([
          '"Object name","Type","Object path"',
          '"plpgsql","Extensions","Extensions/plpgsql"',
          '"plpgsql_call_handler","Functions","PostgreSQL Catalog (pg_catalog)/Functions/plpgsql_call_handler"',
          '"plpgsql_inline_handler(internal)","Functions","PostgreSQL Catalog (pg_catalog)/Functions/plpgsql_inline_handler"',
          '"plpgsql_validator(oid)","Functions","PostgreSQL Catalog (pg_catalog)/Functions/plpgsql_validator"',
          '"plpgsql","Languages","Languages/plpgsql"',
          '"plp, ""odd""\nname","Extensions","Extensions/plp, ""odd""\nname"',
        ].join('\n'));
      } finally {
        pgAdmin.Browser.Nodes = origNodes;
      }
    });
  });
});
