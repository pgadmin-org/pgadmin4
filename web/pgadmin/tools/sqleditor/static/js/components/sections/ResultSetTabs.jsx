/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { affectedText } from './resultSets';
import PropTypes from 'prop-types';
import { Box, Chip, Tab, Tabs } from '@mui/material';
import gettext from 'sources/gettext';

export default function ResultSetTabs({manifest, onSelect, readOnly, rowsTruncated, unsaved=[]}) {
  const active = manifest?.sets.find(item=>item.index === manifest.active);
  const limited = !manifest?.command && (rowsTruncated || active?.rows_truncated);
  const notice = limited && <Box role="status" sx={{px: 1, py: 0.5, color: 'text.secondary'}}>
    {gettext('Row limit reached. Exports include only the retained rows.')}
  </Box>;
  if (!manifest || (manifest.sets.length < 2 && !manifest.truncated)) return notice || null;
  return <>
    {manifest.truncated && <Box role="status" sx={{px: 1, color: 'warning.main'}}>
      {gettext('Only the newest result sets were retained. Older results are unavailable.')}
    </Box>}
    <Box sx={{display: 'flex', alignItems: 'center', borderBottom: 1, borderColor: 'divider'}}>
      <Tabs value={manifest.command?.index ?? manifest.active ?? false} onChange={(_event, index) => onSelect(index)}
        aria-label={gettext('Query results')} variant="scrollable" scrollButtons="auto"
        sx={{minHeight: 32, flex: 1}}>
        {manifest.sets.map((item, pos) => {
          const rows = item.kind === 'rows';
          const tag = (rows ? item.command_tag?.replace(/(?:\s+\d+)+$/, '') : item.command_tag) || gettext('Result');
          const count = item.rows_truncated ? gettext('%s+', item.row_count) : item.row_count;
          let label = rows ? gettext('%s · %s (%s rows)', pos + 1, tag, count)
            : gettext('%s · %s', pos + 1, tag);
          const isUnsaved = unsaved.includes(item.index);
          if (isUnsaved) label += ' *';
          return <Tab key={item.index} value={item.index} title={isUnsaved ? gettext('Unsaved changes') : undefined}
            label={rows && item.available === false ? gettext('%s (unavailable)', label) : label}
            disabled={rows && item.available === false} sx={{minHeight: 32, py: 0.5}} />;
        })}
      </Tabs>
      {readOnly && !manifest.command && <Chip size="small" label={gettext('Read only')} sx={{mx: 1}} />}
    </Box>
    {notice}
    {manifest.command && <Box role="tabpanel" aria-label={gettext('Command summary')}
      sx={{overflow: 'auto', p: 2}}>
      <Box component="h3" sx={{mt: 0, mb: 1, fontSize: '1rem'}}>
        {gettext('Statement %s · %s', manifest.sets.indexOf(manifest.command) + 1, manifest.command.command_tag)}
      </Box>
      {manifest.command.rows_affected != null && <Box sx={{mb: 1}}>
        {affectedText(manifest.command.rows_affected)}
      </Box>}
      <Chip color="success" variant="outlined" size="small" label={gettext('Statement completed')} />
    </Box>}
  </>;
}

ResultSetTabs.propTypes = {
  manifest: PropTypes.object,
  onSelect: PropTypes.func.isRequired,
  readOnly: PropTypes.bool,
  rowsTruncated: PropTypes.bool,
  unsaved: PropTypes.array,
};
