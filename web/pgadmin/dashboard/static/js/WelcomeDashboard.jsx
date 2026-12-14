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
import StorageRoundedIcon from '@mui/icons-material/StorageRounded';
import { getRecentServers } from './recent_servers';
import contoursDark from '../../../static/img/contours/wide-dark.svg';
import contoursLight from '../../../static/img/contours/wide-light.svg';
import slonik from '../../../static/img/contours/slonik.svg';

// Colours for the hero banner in each theme. High contrast has no artwork
// and takes its colours from the theme instead.
const heroStyles = {
  dark: {
    background: `#0a1b2e url(${contoursDark}) right center / cover no-repeat`,
    border: '#2f4a66', heading: '#ffffff', link: '#84d6ff', body: '#c9dcea',
    outline: '#6b8aa6',
  },
  light: {
    background: `#f3faff url(${contoursLight}) right center / cover no-repeat`,
    border: '#c6dcec', heading: '#163550', link: '#326690', body: '#33475b',
    outline: '#326690',
  },
};

const Root = styled('div')(({theme}) => {
  const hero = heroStyles[theme.name] ?? {
    background: theme.palette.background.default,
    border: theme.otherVars.borderColor, heading: theme.palette.text.primary,
    link: theme.otherVars.colorBrand, body: theme.palette.text.primary,
    outline: theme.otherVars.borderColor,
  };
  return {
    height: '100%',
    overflow: 'auto',
    boxSizing: 'border-box',
    // The dashboard panel can be docked narrow, so size by its width.
    containerType: 'inline-size',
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
      '& a': {color: hero.link, fontWeight: 600},
    },
    '& .WelcomeDashboard-intro': {
      margin: 0,
      fontSize: '15px',
      lineHeight: 1.6,
      maxWidth: '620px',
      color: hero.body,
      '& + .WelcomeDashboard-intro': {marginTop: '-6px'},
    },
    '& .WelcomeDashboard-recent': {
      display: 'flex',
      alignItems: 'center',
      gap: '8px',
      flexWrap: 'wrap',
      '& .WelcomeDashboard-recentLabel': {
        fontSize: '13px', fontWeight: 600, color: hero.body, marginRight: '4px',
      },
    },
    '& .WelcomeDashboard-recentServer': {
      height: '30px',
      maxWidth: '240px',
      padding: '0 12px',
      borderRadius: '15px',
      border: `1px solid ${hero.outline}`,
      color: hero.heading,
      fontSize: '13px',
      textTransform: 'none',
      '& .MuiButton-startIcon': {marginRight: '6px'},
      '& span.WelcomeDashboard-recentName': {
        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
      },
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
    '@container (max-width: 720px)': {
      '& .WelcomeDashboard-container': {padding: '16px', gap: '16px'},
      '& .WelcomeDashboard-hero': {padding: '24px'},
      '& .WelcomeDashboard-title': {fontSize: '28px'},
      '& .WelcomeDashboard-version': {marginLeft: 0, flexBasis: '100%'},
    },
    '@container (max-width: 480px)': {
      '& .WelcomeDashboard-hero': {padding: '20px'},
      '& .WelcomeDashboard-mark': {width: '37px', height: '40px'},
      '& .WelcomeDashboard-title': {fontSize: '24px'},
      '& .WelcomeDashboard-action': {flex: '1 1 100%'},
      '& .WelcomeDashboard-recentServer': {maxWidth: '100%'},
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

// The local documentation, or the online copy where it has not been built.
export function helpUrl(pgBrowser, filename) {
  if (pgBrowser?.utils?.help_available) {
    return url_for('help.static', {'filename': filename});
  }
  return `https://www.pgadmin.org/docs/pgadmin4/latest/${filename}`;
}

const getGettingStartedLinks = (pgBrowser) => [
  {
    href: helpUrl(pgBrowser, 'index.html'), target: 'pgadmin_help',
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

// The user's registered servers, or null until known. Fetched again whenever
// a server is added to or removed from the Object Explorer.
function useServers(pgBrowser) {
  const [servers, setServers] = useState(null);

  useEffect(() => {
    let active = true;
    // Only the newest request may update the list, so a slow earlier
    // response cannot overwrite a newer one.
    let latest = 0;
    const check = () => {
      const request = ++latest;
      getApiInstance().get(url_for('sqleditor.get_new_connection_servers'))
        .then(({data}) => {
          // A failure inside the endpoint still answers 200, with
          // status false and an empty list: that is not "no servers".
          if (active && request === latest && data?.data?.status) {
            setServers(Object.values(data.data.result?.server_list ?? {}).flat());
          }
        })
        .catch(() => { /* Leave the page in its neutral state. */ });
    };
    // Expanding a server group adds each of its servers in turn. Removing a
    // group removes its servers with a single event for the group.
    const recheck = _.debounce(check, 300);
    const onTreeChange = (_item, data) => {
      if (data?._type == 'server' || data?._type == 'server_group') {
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

  return servers;
}

// Expand the Object Explorer down to a server and select it.
function selectServer(pgBrowser, server) {
  const tree = pgBrowser?.tree;
  if (!tree) {
    return;
  }
  const path = [`server_group_${server.sgid}`, `server_${server.value}`];
  // As in Search Objects, stop tree state restoration from fighting the
  // selection whilst the path is expanded.
  const suppressPath = '/browser/' + path.join('/');
  const clearSuppression = () => {
    if (tree.suppressEventsForPath === suppressPath) {
      tree.suppressEventsForPath = null;
    }
  };
  tree.suppressEventsForPath = suppressPath;
  tree.findNodeWithToggle(path)
    .then((item) => tree.select(item, true, 'center'))
    .catch(() => { /* The server has gone: nothing to select. */ })
    .finally(clearSuppression);
}

export default function WelcomeDashboard({ pgBrowser }) {
  const servers = useServers(pgBrowser);
  const hasServers = servers && servers.length > 0;
  const recentServers = hasServers ? _.compact(getRecentServers().map(
    (sid) => servers.find((server) => server.value === sid))) : [];
  const version = getVersion(pgBrowser);
  const canAddServer = hasPermission(AllPermissionTypes.OBJECT_REGISTER_SERVER);
  const canImportServers = hasPermission(AllPermissionTypes.TOOLS_IMPORT_EXPORT_SERVERS);
  const addIsPrimary = canAddServer && servers?.length === 0;

  let nextStep = null;
  if (hasServers) {
    nextStep = gettext('Select a server in the Object Explorer to see its sessions, locks and activity here.');
  } else if (servers?.length === 0 && (canAddServer || canImportServers)) {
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
                <a href={helpUrl(pgBrowser, `release_notes_${version.major}_${version.minor}.html`)}
                  target='pgadmin_help' rel='noopener'>{gettext('What\'s new')}</a>
              </div>}
          </div>
          <p className='WelcomeDashboard-intro'>
            {gettext('Manage your PostgreSQL servers, write and tune queries, design schemas and debug functions, all from one place.')}
          </p>
          {nextStep && <p className='WelcomeDashboard-intro'>{nextStep}</p>}
          {recentServers.length > 0 &&
            <div className='WelcomeDashboard-recent'>
              <span className='WelcomeDashboard-recentLabel'>{gettext('Recent')}</span>
              {recentServers.map((server) => (
                <Button key={server.value} className='WelcomeDashboard-recentServer'
                  startIcon={<StorageRoundedIcon fontSize='small' />}
                  title={server.label} onClick={() => selectServer(pgBrowser, server)}>
                  <span className='WelcomeDashboard-recentName'>{server.label}</span>
                </Button>
              ))}
            </div>}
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
              {gettext('Preferences')}
            </Button>
          </div>
        </section>
        <section>
          <h2 className='WelcomeDashboard-sectionTitle'>{gettext('Getting Started')}</h2>
          <div className='WelcomeDashboard-cards'>
            {getGettingStartedLinks(pgBrowser).map(({href, target, Icon, title, text}) => (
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
