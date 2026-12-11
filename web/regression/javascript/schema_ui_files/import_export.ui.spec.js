/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////


import ImportExportSchema, {getFileInfoSchema, getMiscellaneousSchema} from '../../../pgadmin/tools/import_export/static/js/import_export.ui';
import {getCreateView} from '../genericFunctions';

describe('ImportExportSchema', ()=>{





  let importExportSchemaObj = new ImportExportSchema(
    ()=>getFileInfoSchema(),
    ()=>getMiscellaneousSchema(),
    {columns: ()=>[]}
  );

  it('start import export', async ()=>{
    await getCreateView(importExportSchemaObj);
  });

  describe('reject_limit', ()=>{
    const field = ()=>importExportSchemaObj.fields.find((f)=>f.id == 'reject_limit');
    const importIgnore = {is_import: true, format: 'csv', on_error: 'ignore'};

    it('requires PostgreSQL 18', ()=>{
      expect(field().min_version).toBe(180000);
    });

    it.each([
      ['csv import with on_error ignore', importIgnore, false],
      ['text import with on_error ignore', {...importIgnore, format: 'text'}, false],
      ['on_error stop', {...importIgnore, on_error: 'stop'}, true],
      ['binary format', {...importIgnore, format: 'binary'}, true],
      ['export', {...importIgnore, is_import: false}, true],
    ])('disabled for %s', (_desc, state, disabled)=>{
      expect(field().disabled(state)).toBe(disabled);
      expect(field().depChange({...state, reject_limit: '5'})).toEqual(
        disabled ? {reject_limit: null} : undefined
      );
    });
  });

  describe('json format and force_array (PG 19+)', ()=>{
    const formatField = (schema = importExportSchemaObj)=>
      schema.fields.find((f)=>f.id == 'format');
    const forceArrayField = (schema = importExportSchemaObj)=>
      schema.fields.find((f)=>f.id == 'force_array');

    it('includes json option for export on PG 19+', ()=>{
      const schema19 = new ImportExportSchema({columns: ()=>[], serverVersion: 190000});
      const fieldProps = formatField(schema19).type({is_import: false});
      const opts = fieldProps.options.map((o)=>o.value);
      expect(opts).toContain('json');
      expect(fieldProps.optionsReloadBasis).toBe(4);
    });

    it('excludes json option for import or PG < 19', ()=>{
      const schema19 = new ImportExportSchema({columns: ()=>[], serverVersion: 190000});
      const importOpts = formatField(schema19).type({is_import: true}).options.map((o)=>o.value);
      expect(importOpts).not.toContain('json');

      const schema18 = new ImportExportSchema({columns: ()=>[], serverVersion: 180000});
      const export18Opts = formatField(schema18).type({is_import: false}).options.map((o)=>o.value);
      expect(export18Opts).not.toContain('json');
    });

    it('resets format from json to csv when switching to import', ()=>{
      expect(formatField().depChange({is_import: true, format: 'json'})).toEqual({format: 'csv'});
      expect(formatField().depChange({is_import: false, format: 'json'})).toBeUndefined();
    });

    it('requires PostgreSQL 19 for force_array', ()=>{
      expect(forceArrayField().min_version).toBe(190000);
    });

    it.each([
      ['json export', {is_import: false, format: 'json'}, false],
      ['csv export', {is_import: false, format: 'csv'}, true],
      ['text export', {is_import: false, format: 'text'}, true],
      ['binary export', {is_import: false, format: 'binary'}, true],
      ['json import', {is_import: true, format: 'json'}, true],
    ])('force_array disabled for %s', (_desc, state, disabled)=>{
      expect(forceArrayField().disabled(state)).toBe(disabled);
      expect(forceArrayField().depChange({...state, force_array: true})).toEqual(
        disabled ? {force_array: false} : undefined
      );
    });

    it('disables delimiter, null_string, default_string, reject_limit, and force_quote_columns for json', ()=>{
      const jsonState = {is_import: false, format: 'json', on_error: 'ignore'};
      expect(importExportSchemaObj.fields.find((f)=>f.id == 'delimiter').disabled(jsonState)).toBe(true);
      expect(importExportSchemaObj.fields.find((f)=>f.id == 'null_string').disabled(jsonState)).toBe(true);
      expect(importExportSchemaObj.fields.find((f)=>f.id == 'default_string').disabled(jsonState)).toBe(true);
      expect(importExportSchemaObj.fields.find((f)=>f.id == 'reject_limit').disabled(jsonState)).toBe(true);

      const forceQuote = importExportSchemaObj.fields.find((f)=>f.id == 'force_quote_columns');
      expect(forceQuote.disabled(jsonState)).toBe(true);
      expect(forceQuote.disabled({...jsonState, is_query_export: true})).toBe(true);
      expect(forceQuote.disabled({is_import: false, format: 'csv'})).toBe(false);
      expect(forceQuote.disabled({is_import: true, format: 'csv', is_query_export: true})).toBe(false);
      expect(forceQuote.disabled({is_import: true, format: 'csv'})).toBe(true);
    });
  });

});
