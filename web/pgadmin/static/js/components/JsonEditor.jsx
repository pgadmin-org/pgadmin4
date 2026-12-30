/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { useEffect, useMemo, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import gettext from 'sources/gettext';
import CustomPropTypes from '../custom_prop_types';

/* React wrapper for JsonEditor */
export default function JsonEditor({setJsonEditorSize, value, options, className}) {
  const eleRef = useRef();
  const editor = useRef();
  const defaultOptions = {
    mode: 'text',
  };
  const currentMode = useRef(defaultOptions.mode);
  const [createJSONEditor, setCreateJSONEditor] = useState();
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(()=>{
    import('vanilla-jsoneditor').then(
      (module)=>setCreateJSONEditor(()=>module.createJSONEditor),
      ()=>setLoadFailed(true)
    );
  }, []);

  useEffect(()=>{
    if(!createJSONEditor) return;
    /* Create the object only once on mount */
    editor.current = createJSONEditor({
      target: eleRef.current,
      props:{
        ...defaultOptions,
        ...options,
        onChange: (updatedContent) => {
          // Serialize non-text modes (tree/table) with the configured parser
          // so a lossless parser preserves the original number representation
          // (big integers, trailing fractional zeros) instead of being
          // rewritten by the native JSON serializer.
          const serializer = options.parser ?? JSON;
          options.onChange(currentMode.current == 'text' ? updatedContent.text : serializer.stringify(updatedContent.json));
          options.onValidationError(editor.current.validate());
        },
        onChangeMode: (mode) => {
          currentMode.current = mode;
          setJsonEditorSize?.(eleRef.current);
        }
      }
    });
    editor.current.set({text: value}); 
    setJsonEditorSize?.(eleRef.current);
    editor.current.focus();
    return () => {
      // destroy editor
      if (editor.current) {
        editor.current.destroy();
        editor.current = null;
      }
    };
  }, [createJSONEditor]);

  useMemo(() => {
    if(editor.current) {
      if(value != editor.current.get()[currentMode.current]) {
        editor.current.update({text: value});
      }
    }
  }, [value]);

  return (
    <div ref={eleRef} className={className}>{loadFailed && gettext('Failed to load the JSON editor.')}</div>
  );
}

JsonEditor.propTypes = {
  setJsonEditorSize: PropTypes.func,
  value: PropTypes.string,
  options: PropTypes.object,
  className: CustomPropTypes.className,
};
