/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { waitFor } from '@testing-library/react';

import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import { getCreateView, typeFastWithoutAct } from '../genericFunctions';

class EchoSchema extends BaseUISchema {
  constructor() {
    super({src: '', dst: ''});
  }

  get baseFields() {
    return [{
      id: 'src', label: 'Source', type: 'text',
    }, {
      id: 'dst', label: 'Destination', type: 'text', deps: ['src'],
      deferredDepChange: (state)=>Promise.resolve(
        ()=>({dst: 'from ' + state.src})
      ),
    }];
  }
}

describe('deferredDepChange', ()=>{
  it('applies the result for the last of several quick changes', async ()=>{
    const {ctrl} = await getCreateView(new EchoSchema());
    await typeFastWithoutAct(
      ctrl.container.querySelector('[name="src"]'), 'abcdef'
    );
    await waitFor(()=>{
      expect(ctrl.container.querySelector('[name="dst"]').value)
        .toBe('from abcdef');
    });
  });
});
