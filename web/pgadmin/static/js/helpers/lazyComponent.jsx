/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { lazy, Suspense } from 'react';
import gettext from 'sources/gettext';
import ErrorBoundary from './ErrorBoundary';
import Loader from '../components/Loader';

/* Returns a component whose code is loaded when it is first rendered. If that
  fails, only the component is replaced by an error, not the page around it. */
export default function lazyComponent(load) {
  const Component = lazy(load);

  return function LazyComponent(props) {
    return (
      <ErrorBoundary>
        <Suspense fallback={<Loader message={gettext('Loading...')} />}>
          <Component {...props} />
        </Suspense>
      </ErrorBoundary>
    );
  };
}
