/////////////////////////////////////////////////////////////
//
// pgAdmin 4 - PostgreSQL Tools
//
// Copyright (C) 2013 - 2026, The pgAdmin Development Team
// This software is released under the PostgreSQL Licence
//
//////////////////////////////////////////////////////////////
import { ViewPlugin } from '@codemirror/view';

/*
 * In the desktop app, Electron moves keyboard focus to the window's menu
 * bar when Alt is pressed and released on its own. It does not do this when
 * a mouse button is pressed in between (electron/electron#29318), but any
 * further Alt keydown that the page leaves unhandled arms the toggle again,
 * whether or not it is an auto-repeat. Windows auto-repeats a held Alt key,
 * so holding Alt for an Alt+click or Alt+drag multi-cursor/block selection
 * and then releasing it can leave the menu bar focused, and the arrow,
 * Home/End and copy keys then go to the menu instead of the editor. #7773
 *
 * Electron only sees keydown events that the page did not cancel, so cancel
 * the Alt keydowns that follow an Alt+mousedown in the editor until Alt is
 * released. A plain Alt press still focuses the menu bar as before.
 */
export default ViewPlugin.fromClass(class {
  constructor() {
    this.altMouseDown = false;
  }
}, {
  // Observers rather than handlers, as they always run, even when another
  // handler (such as CodeMirror's own mousedown) has already handled it.
  eventObservers: {
    mousedown(e) {
      if (e.altKey) {
        this.altMouseDown = true;
      }
    },
    keydown(e) {
      if (e.key === 'Alt' && this.altMouseDown) {
        e.preventDefault();
      }
    },
    keyup(e) {
      if (e.key === 'Alt') {
        this.altMouseDown = false;
      }
    },
    blur() {
      this.altMouseDown = false;
    },
  },
});
