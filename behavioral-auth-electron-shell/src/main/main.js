'use strict';

const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('path');

const config = require('./config');
const { ApiClient } = require('./apiClient');
const { SensorHub } = require('./sensorHub');
const { EnrollmentFlow } = require('./enrollmentFlow');
const { AuthLoop } = require('./authLoop');
const { TrayController } = require('./tray');

let mainWindow = null;
let tray = null;
let hub = null;
let enrollmentFlow = null;
let authLoop = null;
let apiClient = null;

// 'unconfigured' -> needs backend URL/key + username
// 'enrolling'    -> sensors running, feeding /api/enrollment/events
// 'active'       -> sensors running, feeding /api/auth/tick
let phase = 'unconfigured';
let lastEnrollmentStatus = null;
let lastAuthTick = null;
let recentLog = [];

function log(line) {
  const entry = `[${new Date().toLocaleTimeString()}] ${line}`;
  recentLog = [entry, ...recentLog].slice(0, 50);
  broadcast('log', entry);
  console.log(entry);
}

function broadcast(channel, payload) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(channel, payload);
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 480,
    height: 640,
    resizable: false,
    // Start hidden: on every launch after first-time setup, this shell
    // should run silently in the background and only appear if the user
    // clicks the tray icon. It's shown explicitly in app.on('ready') below,
    // but only when setup actually still needs the user's attention.
    show: false,
    // Tray-style app: hide instead of quitting when closed, matching the
    // "runs quietly in the background" expectation for a sensor shell.
    webPreferences: {
      preload: path.join(__dirname, '..', 'preload', 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  mainWindow.loadFile(path.join(__dirname, '..', 'renderer', 'index.html'));
  mainWindow.on('close', (e) => {
    if (!app.isQuitting) {
      e.preventDefault();
      mainWindow.hide();
    }
  });
}

function showDashboard() {
  if (!mainWindow) return;
  mainWindow.show();
  mainWindow.focus();
}

async function bootstrap() {
  const cfg = config.getConfig();
  if (!config.isConfigured()) {
    phase = 'unconfigured';
    broadcast('state-update', currentState());
    return;
  }
  apiClient = new ApiClient(cfg.apiBaseUrl, cfg.apiKey);
  config.ensureSessionId();
  hub = new SensorHub(() => config.getConfig().userId, () => config.getConfig().sessionId);
  hub.start();

  try {
    const status = await apiClient.getEnrollmentStatus(cfg.userId);
    lastEnrollmentStatus = status;
    const activated = ['keystroke', 'mouse', 'gui_interaction'].every(
      (m) => status.modalities[m] && status.modalities[m].has_active_model
    );
    if (activated) {
      startAuthLoop(cfg.userId);
    } else {
      startEnrollment(cfg.userId);
    }
  } catch (err) {
    log(`Startup status check failed: ${err.message}. Falling back to enrollment flow.`);
    startEnrollment(cfg.userId);
  }
}

function startEnrollment(userId) {
  phase = 'enrolling';
  enrollmentFlow = new EnrollmentFlow(apiClient, hub, userId);
  enrollmentFlow.on('progress', (modality, result) => {
    log(`[enrollment] ${modality}: ${result.vectors_persisted} vector(s) persisted`);
  });
  enrollmentFlow.on('status', (status) => {
    lastEnrollmentStatus = status;
    broadcast('enrollment-progress', status);
  });
  enrollmentFlow.on('error', (msg) => log(`[enrollment error] ${msg}`));
  enrollmentFlow.on('activated', () => {
    log('All required modalities activated — switching to continuous authentication.');
    startAuthLoop(userId);
  });
  enrollmentFlow.start();
  tray?.setStatus('Enrolling…');
  broadcast('state-update', currentState());
}

function startAuthLoop(userId) {
  phase = 'active';
  authLoop = new AuthLoop(apiClient, hub, userId);
  authLoop.on('tick', (result) => {
    lastAuthTick = result;
    const pct = ((result.fused_confidence ?? 0) * 100).toFixed(0);
    tray?.setStatus(`${result.risk_level} (confidence ${pct}%)`);
    broadcast('auth-tick', result);
    // Every tick reaches the tray/gauge, but only non-LOW risk ticks get
    // written to the visible Activity Log — otherwise routine LOW-risk
    // ticks (the vast majority) would drown out the moments that actually
    // need explaining, like why a lock just happened.
    if (result.risk_level && result.risk_level !== 'LOW') {
      const marker = result.risk_level === 'CRITICAL' ? '🔒' : '⚠️';
      log(`${marker} [auth] ${result.risk_level} (${pct}%): ${result.reason || 'no reason given'}`);
    }
  });
  authLoop.on('idle-tick', () => {
    /* no events this window — nothing to report, stay quiet */
  });
  authLoop.on('error', (msg) => log(`[auth error] ${msg}`));
  authLoop.start();
  broadcast('state-update', currentState());
}

function currentState() {
  return {
    phase,
    config: config.getConfig(),
    enrollmentStatus: lastEnrollmentStatus,
    lastAuthTick,
    recentLog,
  };
}

// ---- IPC handlers (see src/preload/preload.js for the exposed surface) ----

ipcMain.handle('get-state', () => currentState());

ipcMain.handle('save-connection', async (_e, { apiBaseUrl, apiKey }) => {
  config.setConnection(apiBaseUrl, apiKey);
  try {
    const client = new ApiClient(apiBaseUrl, apiKey);
    await client.health();
    return { ok: true };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

ipcMain.handle('setup-user', async (_e, { username }) => {
  try {
    const cfg = config.getConfig();
    const client = new ApiClient(cfg.apiBaseUrl, cfg.apiKey);
    let user = await client.findUserByUsername(username);
    if (!user) user = await client.createUser(username);
    config.setUser(user.id, user.username);
    log(`Configured for user "${user.username}" (id=${user.id}).`);
    enableLaunchAtLogin();
    await bootstrap();
    return { ok: true, user };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

/**
 * Registers this app to auto-start at OS login, hidden (no window,
 * no interaction). This is Electron's built-in mechanism — no extra
 * npm dependency needed.
 *
 * IMPORTANT: this is reliable once the app is PACKAGED (npm run dist via
 * electron-builder, already configured in package.json's "build" section)
 * and installed normally. Running via raw `npm start` / `electron .` in
 * dev mode points this at the electron.exe binary in node_modules, which
 * technically works but isn't what you want for a real deployment — package
 * it first if launch-at-login needs to actually be demoed reliably.
 */
function enableLaunchAtLogin() {
  try {
    app.setLoginItemSettings({ openAtLogin: true, args: ['--hidden'] });
    log('Registered to launch automatically at login.');
  } catch (err) {
    log(`Could not register launch-at-login: ${err.message}`);
  }
}

ipcMain.on('gui-interaction', (_e, partialEvent) => {
  if (hub) hub.ingestGuiInteraction(partialEvent);
});

// ---- App lifecycle ----

app.on('ready', async () => {
  createWindow();
  tray = new TrayController({ onShowDashboard: showDashboard, onQuit: () => { app.isQuitting = true; app.quit(); } });

  // First-time setup genuinely needs the user's attention (backend URL,
  // API key, username) — show the window. On every subsequent launch
  // (config already saved from before), stay hidden in the tray and let
  // enrollment/auth run silently; the user only sees it if they click the
  // tray icon.
  if (!config.isConfigured()) {
    showDashboard();
  }

  await bootstrap();
});

app.on('window-all-closed', () => {
  // Tray app: stay resident. Real quit only via tray menu (sets app.isQuitting).
});

app.on('before-quit', () => {
  app.isQuitting = true;
  hub?.stop();
  enrollmentFlow?.stop();
  authLoop?.stop();
  tray?.destroy();
});
