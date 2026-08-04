'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('sensorShell', {
  getState: () => ipcRenderer.invoke('get-state'),
  saveConnection: (apiBaseUrl, apiKey) => ipcRenderer.invoke('save-connection', { apiBaseUrl, apiKey }),
  setupUser: (username) => ipcRenderer.invoke('setup-user', { username }),
  sendGuiInteraction: (partialEvent) => ipcRenderer.send('gui-interaction', partialEvent),

  onStateUpdate: (cb) => ipcRenderer.on('state-update', (_e, state) => cb(state)),
  onEnrollmentProgress: (cb) => ipcRenderer.on('enrollment-progress', (_e, status) => cb(status)),
  onAuthTick: (cb) => ipcRenderer.on('auth-tick', (_e, result) => cb(result)),
  onLog: (cb) => ipcRenderer.on('log', (_e, line) => cb(line)),
});
