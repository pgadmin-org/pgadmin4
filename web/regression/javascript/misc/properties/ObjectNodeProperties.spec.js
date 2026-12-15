/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { useState } from 'react';
import { act, render, screen, waitFor } from '@testing-library/react';
import axios from 'axios';
import MockAdapter from 'axios-mock-adapter';
import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import ObjectNodeProperties from '../../../../pgadmin/misc/properties/ObjectNodeProperties';
import { LayoutDockerContext } from '../../../../pgadmin/static/js/helpers/Layout';
import EventBus from '../../../../pgadmin/static/js/helpers/EventBus';
import { withBrowser } from '../../genericFunctions';

jest.mock('../../../../pgadmin/browser/static/js/node_ajax', ()=>({
  ...jest.requireActual('../../../../pgadmin/browser/static/js/node_ajax'),
  generateNodeUrl: ()=>'/fake_node/obj/',
}));

class OwnerSchema extends BaseUISchema {
  constructor() {
    super({oid: undefined, owner: undefined});
  }

  get idAttribute() {
    return 'oid';
  }

  get baseFields() {
    return [{
      id: 'owner', label: 'Owner', type: 'text', mode: ['properties'],
    }];
  }
}

const treeNodeInfo = {server: {_id: 1, _type: 'server', priority: -1}};
const nodeData = {_id: 42, _type: 'fake_node', label: 'fake'};
const node = {
  getSchema: ()=>new OwnerSchema(),
  hasSQL: false,
  sqlAlterHelp: '',
  sqlCreateHelp: '',
};

// Stands in for withStandardTabInfo, which owns the stale flag.
let markStale;
function PropertiesTab() {
  const [isStale, setIsStale] = useState(true);
  markStale = ()=>setIsStale(true);
  return (
    <ObjectNodeProperties
      node={node} treeNodeInfo={treeNodeInfo} nodeData={nodeData}
      actionType='properties' formType='tab' isActive={true}
      isStale={isStale} setIsStale={setIsStale}
      onEdit={()=>{/* not used */}}
    />
  );
}

describe('ObjectNodeProperties', ()=>{
  const PropertiesTabWithBrowser = withBrowser(PropertiesTab);
  let networkMock;

  beforeAll(()=>{
    networkMock = new MockAdapter(axios);
  });

  afterAll(()=>{
    networkMock.restore();
  });

  it('refetches the properties when the node is marked stale', async ()=>{
    networkMock.onGet('/fake_node/obj/42').replyOnce(
      200, {oid: 42, owner: 'old_owner'}
    ).onGet('/fake_node/obj/42').replyOnce(
      200, {oid: 42, owner: 'new_owner'}
    );

    await act(async ()=>{
      render(
        <LayoutDockerContext.Provider value={{eventBus: new EventBus()}}>
          <PropertiesTabWithBrowser/>
        </LayoutDockerContext.Provider>
      );
    });
    await waitFor(()=>expect(screen.getByDisplayValue('old_owner')).toBeInTheDocument());

    // What the tab sees after the object is edited and saved.
    await act(async ()=>{
      markStale();
    });
    await waitFor(()=>expect(screen.getByDisplayValue('new_owner')).toBeInTheDocument());
    expect(networkMock.history.get.length).toBe(2);
  });
});
