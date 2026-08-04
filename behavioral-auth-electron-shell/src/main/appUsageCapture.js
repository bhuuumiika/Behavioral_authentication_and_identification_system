'use strict';

/**
 * Polls the OS for the current foreground window (via active-win) and
 * emits foreground_gain/foreground_lose transitions. Not a true event hook
 * (no OS API used here pushes window-focus changes to us), so this is
 * poll-based — POLL_INTERVAL_MS trades latency against overhead.
 *
 * Privacy: only application_name and a hash of the window title are ever
 * emitted (matches ApplicationUsageEvent's own contract) — never the raw
 * title text, which could contain document names, URLs, or other content.
 */
const { EventEmitter } = require('events');
const crypto = require('crypto');

const POLL_INTERVAL_MS = 3000;

function hashTitle(title) {
  if (!title) return null;
  return crypto.createHash('sha256').update(title).digest('hex').slice(0, 16);
}

class AppUsageCapture extends EventEmitter {
  constructor() {
    super();
    this._timer = null;
    this._lastApp = null;
  }

  start() {
    if (this._timer) return;
    this._timer = setInterval(() => this._poll(), POLL_INTERVAL_MS);
  }

  stop() {
    if (this._timer) clearInterval(this._timer);
    this._timer = null;
  }

  async _poll() {
    let win;
    try {
      // Lazy require: active-win ships native binaries per-OS; importing
      // it shouldn't crash startup on a platform it doesn't support.
      const activeWin = require('active-win');
      win = await activeWin();
    } catch (err) {
      return; // Not fatal — application_usage is a supplementary modality.
    }
    if (!win || !win.owner) return;

    const appName = win.owner.name;
    if (appName === this._lastApp) return;

    const now = new Date().toISOString();
    if (this._lastApp) {
      this.emit('event', {
        timestamp: now,
        modality: 'application_usage',
        application_name: this._lastApp,
        event_type: 'foreground_lose',
      });
    }
    this.emit('event', {
      timestamp: now,
      modality: 'application_usage',
      application_name: appName,
      window_title_hash: hashTitle(win.title),
      event_type: 'foreground_gain',
    });
    this._lastApp = appName;
  }
}

module.exports = { AppUsageCapture };
