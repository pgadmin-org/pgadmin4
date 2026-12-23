/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import gettext from 'sources/gettext';
import BaseUISchema from 'sources/SchemaView/base_schema.ui';

/* The names of options whose value is a secret.  Each foreign data wrapper
 * defines its own options, so this can only go by the name.  It must end the
 * name, so that a flag such as postgres_fdw's password_required is not hidden.
 */
const SECRET_OPTION_NAME = /(password|passwd|passphrase|secret|token|secret_?key|private_?key|access_?key|api_?key)$|(^|_)pwd$/i;

export function isSecretOptionName(name) {
  return typeof name === 'string' && SECRET_OPTION_NAME.test(name.trim());
}

export default class OptionsSchema extends BaseUISchema {
  constructor(optionID='option', valueID='value', maskSecrets=false) {
    super({
      [optionID]: undefined,
      [valueID]: undefined,
    });
    this.optionID = optionID;
    this.valueID = valueID;
    this.maskSecrets = maskSecrets;
  }

  get baseFields() {
    const obj = this;
    return [{
      id: this.optionID, label: gettext('Option'),
      type: 'text', editable: true, cell: 'text',
      noEmpty: true, width: 220,
    },
    {
      id: this.valueID, label: gettext('Value'),
      type: 'text', editable: true, noEmpty: true, width: 220,
      // Hide the value of an option that looks like a secret, when asked to.
      // The cell depends on the option name, so that renaming the option in
      // the same row hides or shows the value.
      cell: obj.maskSecrets ? (row)=>(
        isSecretOptionName(row?.[obj.optionID]) ? {
          cell: 'password',
          controlProps: {maxLength: null, autoComplete: 'new-password'},
        } : {cell: 'text'}
      ) : 'text',
      ...(obj.maskSecrets ? {deps: [obj.optionID]} : {}),
    }];
  }
}
