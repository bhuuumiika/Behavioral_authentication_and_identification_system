'use strict';

/**
 * The lightest-weight modality: login (once, on shell start), idle_start /
 * idle_end (via Electron's built-in powerMonitor.getSystemIdleState, no
 * extra native dependency needed), and a best-effort logout on quit.
 *
 * "Best-effort" on logout: Electron's 'before-quit' doesn't fire on an
 * abrupt process kill (task manager, power loss), so logout is not
 * guaranteed the way login is. That asymmetry is a known limitation, not
 * an oversight — flagged in the README.
 */
const { EventEmitter } = require('events');
const { powerMonitor } = require('electron');

const IDLE_POLL_MS = 10_000;
const IDLE_THRESHOLD_SECONDS = 60; // matches a typical short-away threshold

class SessionContextCapture extends EventEmitter {
  constructor() {
    super();
    this._timer = null;
    this._isIdle = false;
  }

  start() {
    this._emit('login');
    if (this._timer) return;
    this._timer = setInterval(() => this._pollIdle(), IDLE_POLL_MS);
  }

  stop(emitLogout = true) {
    if (this._timer) clearInterval(this._timer);
    this._timer = null;
    if (emitLogout) this._emit('logout');
  }

  _pollIdle() {
    const idleSeconds = powerMonitor.getSystemIdleState(IDLE_THRESHOLD_SECONDS) === 'active' ? 0 : IDLE_THRESHOLD_SECONDS;
    const nowIdle = idleSeconds >= IDLE_THRESHOLD_SECONDS;
    if (nowIdle && !this._isIdle) {
      this._isIdle = true;
      this._emit('idle_start');
    } else if (!nowIdle && this._isIdle) {
      this._isIdle = false;
      this._emit('idle_end');
    }
  }

  _emit(eventType) {
    this.emit('event', {
      timestamp: new Date().toISOString(),
      modality: 'session_context',
      event_type: eventType,
    });
  }
}

module.exports = { SessionContextCapture };
