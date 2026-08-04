'use strict';

/**
 * Local persisted config for the sensor shell: backend base URL, the
 * X-Internal-Api-Key header value, and which enrolled user/session this
 * install is capturing for. Backed by electron-store (a JSON file under
 * the OS's userData directory) — this is the Electron *main process*, not
 * a claude.ai artifact, so real file-backed storage is fine here.
 */
const Store = require('electron-store');
const { randomUUID } = require('crypto');

const store = new Store({
  name: 'sensor-shell-config',
  defaults: {
    apiBaseUrl: 'http://127.0.0.1:8731',
    apiKey: '',
    userId: null,
    username: null,
    sessionId: null,
  },
});

function getConfig() {
  return {
    apiBaseUrl: store.get('apiBaseUrl'),
    apiKey: store.get('apiKey'),
    userId: store.get('userId'),
    username: store.get('username'),
    sessionId: store.get('sessionId'),
  };
}

function setConnection(apiBaseUrl, apiKey) {
  store.set('apiBaseUrl', apiBaseUrl);
  store.set('apiKey', apiKey);
}

function setUser(userId, username) {
  store.set('userId', userId);
  store.set('username', username);
}

function isConfigured() {
  const cfg = getConfig();
  return Boolean(cfg.apiBaseUrl && cfg.apiKey && cfg.userId);
}

/** One session_id per app launch — matches the wire schema's session_id field. */
function ensureSessionId() {
  let sid = store.get('sessionId');
  if (!sid) {
    sid = randomUUID();
    store.set('sessionId', sid);
  }
  return sid;
}

function resetSessionId() {
  const sid = randomUUID();
  store.set('sessionId', sid);
  return sid;
}

module.exports = { getConfig, setConnection, setUser, isConfigured, ensureSessionId, resetSessionId };
