'use strict';

/**
 * Tray icon + menu. Electron requires real .png files for tray icons;
 * this repo ships a single neutral icon (assets/tray-icon.png) since
 * generating risk-colored icon variants is outside this module's scope —
 * TODO in the README suggests swapping in tray-icon-{ok,warn,lock}.png if
 * you want the icon itself (not just the tooltip) to change color.
 */
const { Tray, Menu, nativeImage } = require('electron');
const path = require('path');

class TrayController {
  constructor({ onShowDashboard, onQuit }) {
    const iconPath = path.join(__dirname, '..', '..', 'assets', 'tray-icon.png');
    this.tray = new Tray(nativeImage.createFromPath(iconPath));
    this.tray.setToolTip('Behavioral Auth Sensor — starting up…');

    const menu = Menu.buildFromTemplate([
      { label: 'Open Dashboard', click: onShowDashboard },
      { type: 'separator' },
      { label: 'Quit', click: onQuit },
    ]);
    this.tray.setContextMenu(menu);
    this.tray.on('click', onShowDashboard);
  }

  setStatus(text) {
    this.tray.setToolTip(`Behavioral Auth Sensor — ${text}`);
  }

  destroy() {
    this.tray.destroy();
  }
}

module.exports = { TrayController };
