/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// Webpack builds the URL of each emitted asset (an image too large to inline,
// for example) from its public path as the asset's module is evaluated. The
// bundles are built with an empty public path, which would make those URLs
// relative to the page, so this is run first in each entry point to point
// them at the generated directory, wherever pgAdmin is mounted.

/* eslint-disable */
/* Do not add let, var, const to this variable */
if (window.resourceBasePath) {
  __webpack_public_path__ = window.resourceBasePath;
}
/* eslint-enable */
