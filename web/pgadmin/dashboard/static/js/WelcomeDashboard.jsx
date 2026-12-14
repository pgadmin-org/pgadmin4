/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { useEffect, useState } from 'react';
import { styled } from '@mui/material/styles';
import gettext from 'sources/gettext';
import url_for from 'sources/url_for';
import _ from 'lodash';
import PropTypes from 'prop-types';
import pgAdmin from 'sources/pgadmin';
import current_user from 'pgadmin.user_management.current_user';
import getApiInstance from '../../../static/js/api_instance';
import { AllPermissionTypes } from '../../../browser/static/js/constants';
import { Button } from '@mui/material';
import AddRoundedIcon from '@mui/icons-material/AddRounded';
import FileUploadOutlinedIcon from '@mui/icons-material/FileUploadOutlined';
import SettingsOutlinedIcon from '@mui/icons-material/SettingsOutlined';
import MenuBookOutlinedIcon from '@mui/icons-material/MenuBookOutlined';
import HelpOutlineOutlinedIcon from '@mui/icons-material/HelpOutlineOutlined';
import PublicOutlinedIcon from '@mui/icons-material/PublicOutlined';
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined';
import OpenInNewRoundedIcon from '@mui/icons-material/OpenInNewRounded';
import contoursDark from '../../../static/img/contours/wide-dark.svg';
import contoursLight from '../../../static/img/contours/wide-light.svg';
import slonik from '../../../static/img/contours/slonik.svg';

// Colours for the hero banner in each theme. High contrast has no artwork
// and takes its colours from the theme instead.
const heroStyles = {
  dark: {
    background: `#0a1b2e url(${contoursDark}) right center / cover no-repeat`,
    border: '#2f4a66', heading: '#ffffff', tagline: '#84d6ff', body: '#c9dcea',
    outline: '#6b8aa6',
  },
  light: {
    background: `#f3faff url(${contoursLight}) right center / cover no-repeat`,
    border: '#c6dcec', heading: '#163550', tagline: '#326690', body: '#33475b',
    outline: '#326690',
  },
};

const Root = styled('div')(({theme}) => {
  const hero = heroStyles[theme.name] ?? {
    background: theme.palette.background.default,
    border: theme.otherVars.borderColor, heading: theme.palette.text.primary,
    tagline: theme.otherVars.colorBrand, body: theme.palette.text.primary,
    outline: theme.otherVars.borderColor,
  };
  return {
    height: '100%',
    overflow: 'auto',
    boxSizing: 'border-box',
    background: theme.palette.grey[400],
    '& .WelcomeDashboard-container': {
      maxWidth: '1160px',
      margin: '0 auto',
      padding: '24px',
      display: 'flex',
      flexDirection: 'column',
      gap: '24px',
    },
    '& .WelcomeDashboard-hero': {
      background: hero.background,
      border: `1px solid ${hero.border}`,
      borderRadius: '14px',
      padding: '32px 40px',
      display: 'flex',
      flexDirection: 'column',
      gap: '12px',
    },
    '& .WelcomeDashboard-heading': {
      display: 'flex',
      alignItems: 'center',
      gap: '16px',
      flexWrap: 'wrap',
    },
    '& .WelcomeDashboard-mark': {
      width: '46px',
      height: '50px',
      background: `url(${slonik}) center / contain no-repeat`,
    },
    '& .WelcomeDashboard-title': {
      margin: 0,
      fontSize: '34px',
      lineHeight: 1.1,
      fontWeight: 300,
      letterSpacing: '-0.5px',
      color: hero.heading,
      '& b': {fontWeight: 700},
    },
    '& .WelcomeDashboard-version': {
      marginLeft: 'auto',
      fontSize: '13px',
      color: hero.body,
      '& a': {color: hero.tagline, fontWeight: 600},
    },
    '& .WelcomeDashboard-tagline': {
      margin: 0,
      fontSize: '13px',
      fontWeight: 600,
      letterSpacing: '2px',
      textTransform: 'uppercase',
      color: hero.tagline,
    },
    '& .WelcomeDashboard-intro': {
      margin: 0,
      fontSize: '15px',
      lineHeight: 1.6,
      maxWidth: '620px',
      color: hero.body,
      '& + .WelcomeDashboard-intro': {marginTop: '-6px'},
    },
    '& .WelcomeDashboard-actions': {
      display: 'flex',
      gap: '12px',
      flexWrap: 'wrap',
      paddingTop: '4px',
    },
    '& .WelcomeDashboard-action': {
      height: '40px',
      padding: '0 20px',
      borderRadius: '8px',
      fontSize: '14px',
      fontWeight: 600,
      textTransform: 'none',
    },
    '& .WelcomeDashboard-primary': {
      backgroundColor: '#326690',
      color: '#fff',
      '&:hover': {backgroundColor: '#285575'},
    },
    '& .WelcomeDashboard-secondary': {
      border: `1px solid ${hero.outline}`,
      color: hero.heading,
    },
    '& .WelcomeDashboard-sectionTitle': {
      margin: '0 0 14px 0',
      fontSize: '16px',
      fontWeight: 600,
      color: theme.palette.text.primary,
    },
    '& .WelcomeDashboard-cards': {
      display: 'grid',
      gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
      gap: '16px',
    },
    '& .WelcomeDashboard-card': {
      position: 'relative',
      display: 'flex',
      flexDirection: 'column',
      gap: '10px',
      padding: '20px',
      borderRadius: '10px',
      textDecoration: 'none',
      backgroundColor: theme.otherVars.tableBg,
      border: `1px solid ${theme.otherVars.borderColor}`,
      color: theme.palette.text.primary,
      '&:hover, &:focus-visible': {borderColor: theme.otherVars.colorBrand},
      '& .WelcomeDashboard-cardIcon': {color: theme.otherVars.colorBrand, fontSize: '28px'},
      '& .WelcomeDashboard-cardExternal': {
        position: 'absolute', top: '16px', right: '16px', fontSize: '16px',
        color: theme.palette.text.muted,
      },
      '&:hover .WelcomeDashboard-cardExternal, &:focus-visible .WelcomeDashboard-cardExternal': {
        color: theme.otherVars.colorBrand,
      },
      '& .WelcomeDashboard-cardTitle': {fontSize: '15px', fontWeight: 600},
      '& .WelcomeDashboard-cardText': {fontSize: '13px', lineHeight: 1.5, color: theme.palette.text.muted},
    },
  };
});

function AddNewServer(pgBrowser) {
  if (pgBrowser?.tree) {
    let i = _.isUndefined(pgBrowser.tree.selected()) ?
        pgBrowser.tree.first(null, false) :
        pgBrowser.tree.selected(),
      serverModule = pgAdmin.Browser.Nodes.server,
      itemData = pgBrowser.tree.itemData(i);

    while (itemData && itemData._type != 'server_group') {
      i = pgBrowser.tree.next(i);
      itemData = pgBrowser.tree.itemData(i);
    }

    if (!itemData) {
      return;
    }

    if (serverModule) {
      serverModule.callbacks.show_obj_properties.apply(
        serverModule, [{
          action: 'create',
        }, i]
      );
    }
  }
}

const getGettingStartedLinks = () => [
  {
    href: url_for('help.static', {'filename': 'index.html'}), target: 'pgadmin_help',
    Icon: HelpOutlineOutlinedIcon, title: gettext('pgAdmin Documentation'),
    text: gettext('How to use every part of pgAdmin, from this version.'),
  },
  {
    href: 'https://www.postgresql.org/docs', target: 'postgres_help',
    Icon: MenuBookOutlinedIcon, title: gettext('PostgreSQL Documentation'),
    text: gettext('The manuals for every supported PostgreSQL release.'),
  },
  {
    href: 'https://www.pgadmin.org', target: 'pgadmin_website',
    Icon: PublicOutlinedIcon, title: gettext('pgAdmin Website'),
    text: gettext('Downloads, news and the latest release information.'),
  },
  {
    href: 'https://www.pgadmin.org/community/', target: 'pgadmin_community',
    Icon: ForumOutlinedIcon, title: gettext('Community Support'),
    text: gettext('Mailing lists and other ways to get help.'),
  },
];

const hasPermission = (permission) =>
  Boolean(current_user.permissions?.includes(permission));

// The running version as major.minor, from APP_VERSION_INT (e.g. 92000).
function getVersion(pgBrowser) {
  const v = parseInt(pgBrowser?.utils?.app_version_int);
  if (!v) {
    return null;
  }
  return {major: Math.floor(v / 10000), minor: Math.floor((v % 10000) / 100)};
}

function countServers(serverList) {
  return _.sumBy(Object.values(serverList ?? {}), (group) => group.length);
}

// Whether the user has any servers registered: null until known. Re-checked
// whenever a server is added to or removed from the Object Explorer.
function useHasServers(pgBrowser) {
  const [hasServers, setHasServers] = useState(null);

  useEffect(() => {
    let active = true;
    const check = () => {
      getApiInstance().get(url_for('sqleditor.get_new_connection_servers'))
        .then(({data}) => {
          if (active) {
            setHasServers(countServers(data?.data?.result?.server_list) > 0);
          }
        })
        .catch(() => { /* Leave the page in its neutral state. */ });
    };
    // Expanding a server group adds each of its servers in turn.
    const recheck = _.debounce(check, 300);
    const onTreeChange = (_item, data) => {
      if (data?._type == 'server') {
        recheck();
      }
    };

    check();
    pgBrowser?.Events?.on('pgadmin-browser:tree:added', onTreeChange);
    pgBrowser?.Events?.on('pgadmin-browser:tree:removed', onTreeChange);
    return () => {
      active = false;
      recheck.cancel();
      pgBrowser?.Events?.off('pgadmin-browser:tree:added', onTreeChange);
      pgBrowser?.Events?.off('pgadmin-browser:tree:removed', onTreeChange);
    };
  }, [pgBrowser]);

  return hasServers;
}

export default function WelcomeDashboard({ pgBrowser }) {
  const hasServers = useHasServers(pgBrowser);
  const version = getVersion(pgBrowser);
  const canAddServer = hasPermission(AllPermissionTypes.OBJECT_REGISTER_SERVER);
  const canImportServers = hasPermission(AllPermissionTypes.TOOLS_IMPORT_EXPORT_SERVERS);
  const addIsPrimary = canAddServer && hasServers === false;

  let nextStep = null;
  if (hasServers) {
    nextStep = gettext('Select a server in the Object Explorer to see its sessions, locks and activity here.');
  } else if (hasServers === false && (canAddServer || canImportServers)) {
    nextStep = gettext('Get started by adding a server, or import the servers you exported from another pgAdmin installation.');
  }

  return (
    <Root>
      <div className='WelcomeDashboard-container'>
        <section className='WelcomeDashboard-hero'>
          <div className='WelcomeDashboard-heading'>
            <div className='WelcomeDashboard-mark' aria-hidden="true" />
            <h1 className='WelcomeDashboard-title'>{gettext('Welcome to')} pg<b>Admin</b></h1>
            {version &&
              <div className='WelcomeDashboard-version'>
                {gettext('Version %s.%s', version.major, version.minor)}
                {' · '}
                <a href={url_for('help.static', {'filename': `release_notes_${version.major}_${version.minor}.html`})}
                  target='pgadmin_help' rel='noopener'>{gettext('What\'s new')}</a>
              </div>}
          </div>
          <p className='WelcomeDashboard-tagline'>
            {gettext('Feature rich')} · {gettext('Maximises PostgreSQL')} · {gettext('Open source')}
          </p>
          <p className='WelcomeDashboard-intro'>
            {gettext('Manage your PostgreSQL servers, write and tune queries, design schemas and debug functions, all from one place.')}
          </p>
          {nextStep && <p className='WelcomeDashboard-intro'>{nextStep}</p>}
          <div className='WelcomeDashboard-actions'>
            {canAddServer &&
              <Button className={'WelcomeDashboard-action ' +
                (addIsPrimary ? 'WelcomeDashboard-primary' : 'WelcomeDashboard-secondary')}
              startIcon={<AddRoundedIcon />} onClick={() => { AddNewServer(pgBrowser); }}>
                {gettext('Add New Server')}
              </Button>}
            {canImportServers &&
              <Button className='WelcomeDashboard-action WelcomeDashboard-secondary'
                startIcon={<FileUploadOutlinedIcon />}
                onClick={() => pgAdmin.Tools?.ImportExportServersModule?.showImportExportServers()}>
                {gettext('Import Servers...')}
              </Button>}
            <Button className='WelcomeDashboard-action WelcomeDashboard-secondary'
              startIcon={<SettingsOutlinedIcon />} onClick={() => pgAdmin.Preferences.show()}>
              {gettext('Configure pgAdmin')}
            </Button>
          </div>
        </section>
        <section>
          <h2 className='WelcomeDashboard-sectionTitle'>{gettext('Getting Started')}</h2>
          <div className='WelcomeDashboard-cards'>
            {getGettingStartedLinks().map(({href, target, Icon, title, text}) => (
              <a key={href} href={href} target={target} rel="noopener" className='WelcomeDashboard-card'>
                <Icon className='WelcomeDashboard-cardIcon' />
                <OpenInNewRoundedIcon className='WelcomeDashboard-cardExternal'
                  titleAccess={gettext('Opens in a new tab')} />
                <span className='WelcomeDashboard-cardTitle'>{title}</span>
                <span className='WelcomeDashboard-cardText'>{text}</span>
              </a>
            ))}
          </div>
        </section>
      </div>
    </Root>
  );
}


WelcomeDashboard.propTypes = {
  pgBrowser: PropTypes.object.isRequired
};
