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

  it('leaves ESCAPE to follow QUOTE by default', ()=>{
    const schema = new ImportExportSchema({columns: ()=>[]});
    expect(schema.defaults.quote).toBe('"');
    expect(schema.defaults.escape).toBeUndefined();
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

  describe('PostgreSQL 18 and 19 COPY options', ()=>{
    const schemaFor = (serverVersion)=>new ImportExportSchema({columns: ()=>[], serverVersion: serverVersion});
    const optionValues = (schema, id)=>schema.fields.find((f)=>f.id == id).options.map((o)=>o.value);

    it.each([
      [170000, ['stop', 'ignore'], ['default', 'verbose']],
      [180000, ['stop', 'ignore'], ['default', 'verbose', 'silent']],
      [190000, ['stop', 'ignore', 'set_null'], ['default', 'verbose', 'silent']],
    ])('offers the options supported by server version %i', (version, onError, logVerbosity)=>{
      const schema = schemaFor(version);
      expect(optionValues(schema, 'on_error')).toEqual(onError);
      expect(optionValues(schema, 'log_verbosity')).toEqual(logVerbosity);
    });

    describe('header_lines', ()=>{
      const field = ()=>schemaFor(190000).fields.find((f)=>f.id == 'header_lines');
      const csvImport = {is_import: true, format: 'csv', header: true};

      it('requires PostgreSQL 19', ()=>{
        expect(field().min_version).toBe(190000);
      });

      it.each([
        ['csv import with header', csvImport, false],
        ['header off', {...csvImport, header: false}, true],
        ['text format', {...csvImport, format: 'text'}, true],
        ['binary format', {...csvImport, format: 'binary'}, true],
        ['export', {...csvImport, is_import: false}, true],
      ])('disabled for %s', (_desc, state, disabled)=>{
        expect(field().disabled(state)).toBe(disabled);
        expect(field().depChange({...state, header_lines: 3})).toEqual(
          disabled ? {header_lines: null} : undefined
        );
      });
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

    it('resets saved json format on load when unsupported', ()=>{
      const schema18 = new ImportExportSchema({columns: ()=>[], serverVersion: 180000});
      const export18 = {is_import: false, format: 'json'};
      schema18.initialise(export18);
      expect(export18.format).toBe('csv');

      const schema19 = new ImportExportSchema({columns: ()=>[], serverVersion: 190000});
      const import19 = {is_import: true, format: 'json'};
      schema19.initialise(import19);
      expect(import19.format).toBe('csv');

      const export19 = {is_import: false, format: 'json'};
      schema19.initialise(export19);
      expect(export19.format).toBe('json');
    });

    it('forces is_import and freeze to false on load for query export so json remains available on PG 19+', ()=>{
      const schema19 = new ImportExportSchema({
        columns: ()=>[],
        isQueryExport: true,
        serverVersion: 190000,
      });
      const queryExportAfterImport = {
        is_query_export: true,
        is_import: true,
        freeze: true,
        format: 'csv',
      };
      schema19.initialise(queryExportAfterImport);
      expect(queryExportAfterImport.is_import).toBe(false);
      expect(queryExportAfterImport.freeze).toBe(false);
      const opts = formatField(schema19).type(queryExportAfterImport).options.map((o)=>o.value);
      expect(opts).toContain('json');
      expect(forceArrayField(schema19).disabled({...queryExportAfterImport, format: 'json'})).toBe(false);

      const queryExportSavedJson = {
        is_query_export: true,
        is_import: true,
        format: 'json',
      };
      schema19.initialise(queryExportSavedJson);
      expect(queryExportSavedJson.is_import).toBe(false);
      expect(queryExportSavedJson.format).toBe('json');

      const schema18 = new ImportExportSchema({
        columns: ()=>[],
        isQueryExport: true,
        serverVersion: 180000,
      });
      const queryExport18 = {
        is_query_export: true,
        is_import: true,
        format: 'json',
      };
      schema18.initialise(queryExport18);
      expect(queryExport18.is_import).toBe(false);
      expect(queryExport18.format).toBe('csv');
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
