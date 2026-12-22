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

});
