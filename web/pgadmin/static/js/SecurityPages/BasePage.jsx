import { Box, Button, darken } from '@mui/material';
import { styled } from '@mui/material/styles';
import { useSnackbar } from 'notistack';
import { useEffect } from 'react';
import { MESSAGE_TYPE, NotifierMessage } from '../components/FormComponents';
import { FinalNotifyContent } from '../helpers/Notifier';
import PropTypes from 'prop-types';
import CustomPropTypes from '../custom_prop_types';
import gettext from 'sources/gettext';
import AnimatedContours from '../components/AnimatedContours';
import slonikMark from '../../img/contours/slonik.svg';

const StyledBox = styled('div')(({theme}) => ({
  backgroundColor: theme.palette.background.default,
  color: theme.palette.text.primary,
  display: 'flex',
  height: '100%',
  '& .BasePage-panel': {
    position: 'relative',
    overflow: 'hidden',
    width: '40%',
    maxWidth: '560px',
    flexShrink: 0,
    boxSizing: 'border-box',
    padding: '56px',
    display: 'flex',
    flexDirection: 'column',
    justifyContent: 'space-between',
    color: '#fff',
    '& > :not([data-test="animated-contours"])': {
      position: 'relative',
      zIndex: 1,
    },
    [theme.breakpoints.down('md')]: {
      display: 'none',
    },
  },
  '& .BasePage-brand': {
    display: 'flex',
    alignItems: 'center',
    gap: '12px',
    fontSize: '22px',
    fontWeight: 300,
  },
  '& .BasePage-mark': {
    width: '36px',
    height: '38px',
    background: `url(${slonikMark}) center / contain no-repeat`,
  },
  '& .BasePage-tagline': {
    margin: 0,
    fontSize: '34px',
    lineHeight: 1.2,
    fontWeight: 300,
    letterSpacing: '-0.5px',
  },
  '& .BasePage-subtitle': {
    margin: '14px 0 0 0',
    fontSize: '15px',
    lineHeight: 1.55,
    color: '#a5cbe2',
    maxWidth: '380px',
  },
  '& .BasePage-main': {
    flex: 1,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    padding: '48px',
    overflow: 'auto',
  },
  '& .BasePage-pageContent': {
    display: 'flex',
    flexDirection: 'column',
    width: '100%',
    maxWidth: '400px',
    maxHeight: '100%',
    '& .BasePage-title': {
      margin: '0 0 20px 0',
      fontSize: '28px',
      fontWeight: 600,
    },
    '& .BasePage-button': {
      backgroundColor: loginBtnBg,
      color: '#fff',
      padding: '8px 16px',
      width: '100%',
      '&:hover': {
        backgroundColor: darken(loginBtnBg, 0.15),
      },
      '&.Mui-disabled': {
        opacity: 0.60,
        color: '#fff'
      },
    }
  },
}));

const loginBtnBg = '#326690';

export function SecurityButton({...props}) {

  return <Button type="submit" className='BasePage-button' {...props} />;
}

export default function BasePage({title,  children, messages}) {
  const snackbar = useSnackbar();
  useEffect(()=>{
    messages?.forEach((message)=>{
      let options = {
        autoHideDuration: null,
        content:(key)=>{
          if(Array.isArray(message[0])) message[0] = message[0][0];
          const type = Object.values(MESSAGE_TYPE).includes(message[0]) ? message[0] : MESSAGE_TYPE.INFO;
          return <FinalNotifyContent>
            <NotifierMessage type={type} message={message[1]} closable={true} onClose={()=>{snackbar.closeSnackbar(key);}} style={{maxWidth: '400px'}} />
          </FinalNotifyContent>;
        }
      };
      options.content.displayName = 'content';
      snackbar.enqueueSnackbar(options);
    });
  }, [messages]);
  return (
    <StyledBox>
      <Box className='BasePage-panel'>
        <AnimatedContours />
        <div className='BasePage-brand'>
          <div className='BasePage-mark' aria-hidden="true" />
          <span>pg<b>Admin</b></span>
        </div>
        <div>
          <p className='BasePage-tagline'>
            {gettext('Feature rich.')}<br />
            {gettext('Maximises PostgreSQL.')}<br />
            <b>{gettext('Open source.')}</b>
          </p>
          <p className='BasePage-subtitle'>
            {gettext('Open source administration and development for PostgreSQL.')}
          </p>
        </div>
        <div />
      </Box>
      <Box className='BasePage-main' component="main">
        <Box className='BasePage-pageContent'>
          <h1 className='BasePage-title'>{title}</h1>
          <Box sx={{ display: 'flex', flexDirection: 'column', minHeight: 0 }}>{children}</Box>
        </Box>
      </Box>
    </StyledBox>
  );
}

BasePage.propTypes = {
  title: PropTypes.string,
  children: CustomPropTypes.children,
  messages: PropTypes.arrayOf(PropTypes.array)
};
