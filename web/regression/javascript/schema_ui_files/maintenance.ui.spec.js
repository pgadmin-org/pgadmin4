/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import MaintenanceSchema, {getVacuumSchema} from '../../../pgadmin/tools/maintenance/static/js/maintenance.ui';
import {getCreateView} from '../genericFunctions';

describe('MaintenanceSchema', ()=>{




  let backupSchemaObj = new MaintenanceSchema(
    ()=> getVacuumSchema(),
    {
      nodeInfo: {schema: {label: 'public'}, server: {version: 90400}}
    }
  );

  it('start maintenance', async ()=>{
    await getCreateView(backupSchemaObj);
  });

  describe('ONLY option', ()=>{
    const getOnlyField = (nodeInfo)=>{
      let vacuumSchemaObj = getVacuumSchema();
      vacuumSchemaObj.top = new MaintenanceSchema(
        ()=> vacuumSchemaObj, {nodeInfo: nodeInfo}
      );
      return vacuumSchemaObj.fields.find((f)=>f.id == 'only');
    };
    const tableNode = {
      schema: {label: 'public'}, table: {label: 'tbl'},
      server: {version: 180000},
    };

    it('is gated on PostgreSQL 18', ()=>{
      expect(getOnlyField(tableNode).min_version).toBe(180000);
    });

    const partitionNode = {
      schema: {label: 'public'}, table: {label: 'parent'},
      partition: {label: 'part'}, server: {version: 180000},
    };

    it.each([
      ['VACUUM', 'a table', tableNode],
      ['ANALYZE', 'a table', tableNode],
      ['VACUUM', 'a partition', partitionNode],
      ['ANALYZE', 'a partition', partitionNode],
    ])('is enabled for %s on %s', (op, _desc, nodeInfo)=>{
      let field = getOnlyField(nodeInfo);
      let state = {op: op, only: true};
      expect(field.visible(state)).toBe(true);
      expect(field.disabled(state)).toBe(false);
      expect(state.only).toBe(true);
    });

    it.each(['REINDEX', 'CLUSTER'])('is cleared for %s', (op)=>{
      let field = getOnlyField(tableNode);
      let state = {op: op, only: true};
      expect(field.visible(state)).toBe(false);
      expect(field.disabled(state)).toBe(true);
      expect(state.only).toBe(false);
    });

    it.each([
      ['a database', {server: {version: 180000}}],
      ['a materialized view', {
        schema: {label: 'public'}, mview: {label: 'mv'},
        server: {version: 180000},
      }],
    ])('is cleared for %s', (_desc, nodeInfo)=>{
      let field = getOnlyField(nodeInfo);
      let state = {op: 'VACUUM', only: true};
      expect(field.visible(state)).toBe(false);
      expect(field.disabled(state)).toBe(true);
      expect(state.only).toBe(false);
    });
  });

  describe('REPACK', ()=>{
    const getOpOptions = (nodeInfo)=>{
      let schemaObj = new MaintenanceSchema(()=> getVacuumSchema(), {nodeInfo});
      return schemaObj.fields.find((f)=>f.id == 'op').options;
    };
    const getRepackField = (id, nodeInfo)=>{
      let vacuumSchemaObj = getVacuumSchema();
      vacuumSchemaObj.top = new MaintenanceSchema(
        ()=> vacuumSchemaObj, {nodeInfo: nodeInfo}
      );
      return vacuumSchemaObj.fields.find((f)=>f.id == id);
    };
    const server = {version: 190000};
    const databaseNode = {server};
    const tableNode = {
      schema: {label: 'public'}, table: {label: 'tbl'}, server,
    };
    const partitionedNode = {
      schema: {label: 'public'}, table: {label: 'tbl', is_partitioned: true},
      server,
    };
    const partitionNode = {
      schema: {label: 'public'}, table: {label: 'parent', is_partitioned: true},
      partition: {label: 'part', is_partitioned: false}, server,
    };
    const indexNode = {
      schema: {label: 'public'}, table: {label: 'tbl'},
      index: {label: 'idx'}, server,
    };

    it('is offered on PostgreSQL 19 and later only', ()=>{
      expect(getOpOptions({...tableNode, server: {version: 180000}})
        .map((o)=>o.value)).not.toContain('REPACK');
      expect(getOpOptions(tableNode).map((o)=>o.value)).toContain('REPACK');
    });

    it.each([
      ['a schema', {schema: {label: 'public'}, server}, true],
      ['a materialized view', {
        schema: {label: 'public'}, mview: {label: 'mv'}, server,
      }, true],
      ['a database', databaseNode, false],
      ['a table', tableNode, false],
    ])('disabled state on %s', (_desc, nodeInfo, disabled)=>{
      let repack = getOpOptions(nodeInfo).find((o)=>o.value == 'REPACK');
      expect(Boolean(repack.disabled)).toBe(disabled);
    });

    it.each(['repack_analyze', 'repack_concurrently', 'repack_using_index'])(
      '%s is gated on PostgreSQL 19 and cleared for other operations', (id)=>{
        let field = getRepackField(id, tableNode);
        expect(field.min_version).toBe(190000);
        let state = {op: 'VACUUM', [id]: true};
        expect(field.visible(state)).toBe(false);
        expect(field.disabled(state)).toBe(true);
        expect(state[id]).toBe(false);
      });

    it.each([
      ['a table', tableNode, false],
      ['a partition', partitionNode, false],
      ['an index', indexNode, false],
      ['a database', databaseNode, true],
      ['a partitioned table', partitionedNode, true],
    ])('ANALYZE and CONCURRENTLY on %s', (_desc, nodeInfo, disabled)=>{
      for (let id of ['repack_analyze', 'repack_concurrently']) {
        let field = getRepackField(id, nodeInfo);
        let state = {op: 'REPACK', [id]: true};
        expect(field.visible(state)).toBe(true);
        expect(field.disabled(state)).toBe(disabled);
        expect(state[id]).toBe(!disabled);
      }
    });

    it('USING INDEX is optional on a table and database', ()=>{
      for (let nodeInfo of [tableNode, databaseNode]) {
        let field = getRepackField('repack_using_index', nodeInfo);
        let state = {op: 'REPACK', repack_using_index: false};
        expect(field.disabled(state)).toBe(false);
        expect(state.repack_using_index).toBe(false);
      }
    });

    it('USING INDEX is forced on for an index', ()=>{
      let field = getRepackField('repack_using_index', indexNode);
      let state = {op: 'REPACK', repack_using_index: false};
      expect(field.disabled(state)).toBe(true);
      expect(state.repack_using_index).toBe(true);
    });
  });

});

