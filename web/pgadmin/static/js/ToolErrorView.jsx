import { useEffect } from 'react';
import PropTypes from 'prop-types';
import gettext from 'sources/gettext';
import { LAYOUT_EVENTS } from './helpers/Layout';
import { styled } from '@mui/material/styles';
import { FormHelperText } from '@mui/material';
import { SafeMessage } from './components/SafeMessage';
import { useApplicationState } from '../../settings/static/ApplicationStateProvider';
import { registerMainWindowListener } from './utils';

const StyledBox = styled('div')(({theme}) => ({
  color: theme.palette.text.primary,
  margin: '24px auto 12px',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  height: '100%',
}));

export default function ToolErrorView({error, panelId, panelDocker}){
  const { deleteToolData } = useApplicationState();
  useEffect(()=>{
    return registerMainWindowListener(panelDocker.eventBus, LAYOUT_EVENTS.CLOSING, (id)=>{
      if(panelId == id) {
        panelDocker.close(panelId, true);
        deleteToolData(panelId);
      }
    });
  }, []);

  let err_msg = gettext('An error occurred while opening the tool: %s', error ?? '');
  return  (<StyledBox>
    <FormHelperText variant="outlined" error={true} style={{marginLeft: '4px'}}><SafeMessage text={err_msg} /></FormHelperText>
  </StyledBox>);
}

ToolErrorView.propTypes = {
  error: PropTypes.string,
  panelId: PropTypes.string,
  panelDocker: PropTypes.object,
};