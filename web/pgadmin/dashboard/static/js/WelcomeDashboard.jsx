/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

import { styled } from '@mui/material/styles';
import gettext from 'sources/gettext';
import _ from 'lodash';
import PropTypes from 'prop-types';
import pgAdmin from 'sources/pgadmin';
import { Button } from '@mui/material';
import AddRoundedIcon from '@mui/icons-material/AddRounded';
import SettingsOutlinedIcon from '@mui/icons-material/SettingsOutlined';
import MenuBookOutlinedIcon from '@mui/icons-material/MenuBookOutlined';
import PublicOutlinedIcon from '@mui/icons-material/PublicOutlined';
import RssFeedOutlinedIcon from '@mui/icons-material/RssFeedOutlined';
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined';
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
      padding: '48px',
      display: 'flex',
      flexDirection: 'column',
      gap: '18px',
    },
    '& .WelcomeDashboard-heading': {
      display: 'flex',
      alignItems: 'center',
      gap: '16px',
      flexWrap: 'wrap',
    },
    '& .WelcomeDashboard-mark': {
      width: '56px',
      height: '60px',
      background: `url(${slonik}) center / contain no-repeat`,
    },
    '& .WelcomeDashboard-title': {
      margin: 0,
      fontSize: '40px',
      lineHeight: 1.1,
      fontWeight: 300,
      letterSpacing: '-0.5px',
      color: hero.heading,
      '& b': {fontWeight: 700},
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
      maxWidth: '560px',
      color: hero.body,
    },
    '& .WelcomeDashboard-actions': {
      display: 'flex',
      gap: '12px',
      flexWrap: 'wrap',
      paddingTop: '6px',
    },
    '& .WelcomeDashboard-action': {
      height: '44px',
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
    href: 'https://www.postgresql.org/docs', target: 'postgres_help',
    Icon: MenuBookOutlinedIcon, title: gettext('PostgreSQL Documentation'),
    text: gettext('The manuals for every supported PostgreSQL release.'),
  },
  {
    href: 'https://www.pgadmin.org', target: 'pgadmin_website',
    Icon: PublicOutlinedIcon, title: gettext('pgAdmin Website'),
    text: gettext('Downloads, documentation and news about pgAdmin.'),
  },
  {
    href: 'https://planet.postgresql.org', target: 'planet_website',
    Icon: RssFeedOutlinedIcon, title: gettext('Planet PostgreSQL'),
    text: gettext('Blog posts from across the PostgreSQL community.'),
  },
  {
    href: 'https://www.postgresql.org/community', target: 'postgres_website',
    Icon: ForumOutlinedIcon, title: gettext('Community Support'),
    text: gettext('Mailing lists and other ways to get help.'),
  },
];

export default function WelcomeDashboard({ pgBrowser }) {
  return (
    <Root>
      <div className='WelcomeDashboard-container'>
        <section className='WelcomeDashboard-hero'>
          <div className='WelcomeDashboard-heading'>
            <div className='WelcomeDashboard-mark' aria-hidden="true" />
            <h1 className='WelcomeDashboard-title'>{gettext('Welcome to')} pg<b>Admin</b></h1>
          </div>
          <p className='WelcomeDashboard-tagline'>
            {gettext('Feature rich')} · {gettext('Maximises PostgreSQL')} · {gettext('Open Source')}
          </p>
          <p className='WelcomeDashboard-intro'>
            {gettext(
              'pgAdmin is an Open Source administration and management tool for the PostgreSQL database. It includes a graphical administration interface, an SQL query tool, a procedural code debugger and much more. The tool is designed to answer the needs of developers, DBAs and system administrators alike.'
            )}
          </p>
          <div className='WelcomeDashboard-actions'>
            <Button className='WelcomeDashboard-action WelcomeDashboard-primary'
              startIcon={<AddRoundedIcon />} onClick={() => { AddNewServer(pgBrowser); }}>
              {gettext('Add New Server')}
            </Button>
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
