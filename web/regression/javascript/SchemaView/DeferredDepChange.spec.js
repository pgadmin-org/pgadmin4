/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { act, waitFor } from '@testing-library/react';

import BaseUISchema from 'sources/SchemaView/base_schema.ui';
import { getCreateView, typeFastWithoutAct } from '../genericFunctions';

class EchoSchema extends BaseUISchema {
  constructor() {
    super({src: '', dst: ''});
    this.oldStates = [];
    this.topStates = [];
  }

  get baseFields() {
    return [{
      id: 'src', label: 'Source', type: 'text',
    }, {
      id: 'dst', label: 'Destination', type: 'text', deps: ['src'],
      deferredDepChange: (state, source, topState, actionObj)=>{
        this.oldStates.push(actionObj.oldState);
        this.topStates.push(topState);
        return Promise.resolve(()=>({dst: 'from ' + state.src}));
      },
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

  it('keeps earlier queued changes out of the state it hands on', async ()=>{
    const schema = new EchoSchema();
    const {ctrl} = await getCreateView(schema);
    await typeFastWithoutAct(
      ctrl.container.querySelector('[name="src"]'), 'abcdef'
    );
    await waitFor(()=>{
      expect(ctrl.container.querySelector('[name="dst"]').value)
        .toBe('from abcdef');
    });
    expect(schema.oldStates.length).toBeGreaterThan(1);
    for(const oldState of schema.oldStates) {
      expect(oldState).not.toHaveProperty('__deferred__');
    }
    for(const topState of schema.topStates) {
      expect(topState).not.toHaveProperty('__deferred__');
    }
  });

  it('applies a change made in the same update as a reset', async ()=>{
    const schema = new EchoSchema();
    const {ctrl} = await getCreateView(schema);
    const dst = ()=>ctrl.container.querySelector('[name="dst"]').value;
    await typeFastWithoutAct(ctrl.container.querySelector('[name="src"]'), 'a');
    await waitFor(()=>expect(dst()).toBe('from a'));

    await act(async ()=>{
      schema.state.reset();
      schema.state.setUnpreparedData(['src'], 'x');
    });
    await waitFor(()=>expect(dst()).toBe('from x'));
  });
});
