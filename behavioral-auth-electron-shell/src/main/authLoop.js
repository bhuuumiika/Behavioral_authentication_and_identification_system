'use strict';

/**
 * Runs once the user is ACTIVE (post-enrollment). On the same 15s cadence
 * as enrollment flushing, drains whatever the sensor hub has buffered
 * across all modalities and posts a single /api/auth/tick — the backend's
 * AuthenticationEngine fuses per-modality scores (Module 4) and returns a
 * confidence + risk_level + policy_action for this shell to react to.
 *
 * This shell does NOT itself lock the screen or show OS notifications —
 * that already happens server-side (see app/platform/windows_control.py
 * and app/services/notification_service.py, both wired into Module 4's
 * PolicyEngine). This loop's only job is to keep feeding it data and to
 * reflect the result in the tray/dashboard for visibility.
 */
const { EventEmitter } = require('events');
const { MODALITIES } = require('./sensorHub');

const TICK_INTERVAL_MS = 15_000;

class AuthLoop extends EventEmitter {
  constructor(apiClient, sensorHub, userId) {
    super();
    this.api = apiClient;
    this.hub = sensorHub;
    this.userId = userId;
    this._timer = null;
  }

  start() {
    if (this._timer) return;
    this._timer = setInterval(() => this._tick(), TICK_INTERVAL_MS);
    this._tick(); // don't wait a full interval for the first reading
  }

  stop() {
    if (this._timer) clearInterval(this._timer);
    this._timer = null;
  }

  async _tick() {
    const windowEnd = new Date().toISOString();
    const events = MODALITIES.flatMap((m) => this.hub.drain(m));
    if (events.length === 0) {
      this.emit('idle-tick');
      return;
    }
    try {
      const result = await this.api.authTick(this.userId, this.hub._getSessionId(), events, windowEnd);
      this.emit('tick', result); // AuthTickResponse: confidence, risk_level, policy_action, ...
    } catch (err) {
      this.emit('error', `authTick failed: ${err.message}`);
    }
  }
}

module.exports = { AuthLoop };
