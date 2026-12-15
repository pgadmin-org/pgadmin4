/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////

// The slowly moving contour-line background used behind the login and
// other pre-login pages. It is purely decorative and fills its nearest
// positioned ancestor; motion is only applied when the user has not asked
// the system to reduce it.

import { styled, keyframes } from '@mui/material/styles';
import panelBase from '../../img/contours/panel-base.svg';
import panelGlint from '../../img/contours/panel-glint.svg';
import panelDeep from '../../img/contours/panel-deep.svg';

const drift1 = keyframes`
  0%, 100% { transform: translate(0, 0) scale(1.02); }
  50% { transform: translate(-2.2%, 1.2%) scale(1.06); }
`;
const drift2 = keyframes`
  0%, 100% { transform: translate(0, 0) scale(1.06); }
  50% { transform: translate(2.6%, -1.6%) scale(1.02); }
`;
const breathe = keyframes`
  0%, 100% { opacity: 0.75; }
  50% { opacity: 1; }
`;
const sweep = keyframes`
  0% { mask-position: 100% 0; opacity: 0.75; }
  70% { mask-position: 0% 0; opacity: 0.9; }
  71%, 100% { mask-position: 0% 0; opacity: 0; }
`;
const pulse = keyframes`
  0%, 100% { opacity: 0.55; transform: scale(1); }
  50% { opacity: 1; transform: scale(1.08); }
`;

const glowGradient = (rgba) => `radial-gradient(circle, ${rgba} 0%, transparent 62%)`;
const sweepMask = 'linear-gradient(100deg, transparent 42%, #000 50%, transparent 58%)';
const motionSafe = '@media (prefers-reduced-motion: no-preference)';

const Root = styled('div')({
  position: 'absolute',
  inset: 0,
  overflow: 'hidden',
  pointerEvents: 'none',
  zIndex: 0,
  background: 'radial-gradient(ellipse 80% 70% at 60% 45%, #0f2741 0%, #0a1b2e 55%, #061220 100%)',
  '& .AnimatedContours-orb': {
    position: 'absolute',
    borderRadius: '50%',
    filter: 'blur(40px)',
  },
  '& .AnimatedContours-o1': {
    left: '10%', top: '15%', width: '85%', height: '60%',
    background: glowGradient('rgba(50,102,144,0.55)'),
    [motionSafe]: {animation: `${pulse} 8s ease-in-out infinite`},
  },
  '& .AnimatedContours-o2': {
    left: '-30%', top: '70%', width: '75%', height: '52%',
    background: glowGradient('rgba(35,77,110,0.6)'),
    [motionSafe]: {animation: `${pulse} 11s ease-in-out -3s infinite`},
  },
  '& .AnimatedContours-o3': {
    left: '65%', top: '-15%', width: '60%', height: '42%',
    background: glowGradient('rgba(41,92,133,0.45)'),
    [motionSafe]: {animation: `${pulse} 9.5s ease-in-out -6s infinite`},
  },
  '& .AnimatedContours-layer': {
    position: 'absolute',
    inset: '-6%',
    background: 'center / cover no-repeat',
  },
  '& .AnimatedContours-deep': {
    backgroundImage: `url(${panelDeep})`,
    opacity: 0.9,
    [motionSafe]: {animation: `${drift2} 26s ease-in-out infinite`},
  },
  '& .AnimatedContours-base': {
    backgroundImage: `url(${panelBase})`,
    [motionSafe]: {animation: `${drift1} 20s ease-in-out infinite, ${breathe} 7s ease-in-out infinite`},
  },
  '& .AnimatedContours-glint': {
    backgroundImage: `url(${panelGlint})`,
    opacity: 0,
    maskImage: sweepMask,
    maskSize: '300% 100%',
    maskRepeat: 'no-repeat',
    maskPosition: '100% 0',
    [motionSafe]: {
      animation: `${drift1} 20s ease-in-out infinite, ${sweep} 7s cubic-bezier(.45,0,.55,1) 1.2s infinite`,
    },
  },
  '& .AnimatedContours-vignette': {
    position: 'absolute',
    inset: 0,
    background: 'radial-gradient(ellipse 75% 70% at 50% 45%, transparent 55%, rgba(4,12,22,0.55) 100%)',
  },
});

export default function AnimatedContours() {
  return (
    <Root aria-hidden="true" data-test="animated-contours">
      <div className="AnimatedContours-orb AnimatedContours-o1" />
      <div className="AnimatedContours-orb AnimatedContours-o2" />
      <div className="AnimatedContours-orb AnimatedContours-o3" />
      <div className="AnimatedContours-layer AnimatedContours-deep" />
      <div className="AnimatedContours-layer AnimatedContours-base" />
      <div className="AnimatedContours-layer AnimatedContours-glint" />
      <div className="AnimatedContours-vignette" />
    </Root>
  );
}
