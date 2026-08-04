'use strict';

/**
 * Drives Module 3's enrollment endpoints. Starts (idempotent) enrollment
 * sessions for every modality the sensor hub can produce, flushes buffered
 * events on a fixed cadence, and polls status until the backend reports
 * every modality in REQUIRED_MODALITIES_FOR_ACTIVATION as having an active
 * model (see app/services/enrollment_engine.py — keystroke, mouse,
 * gui_interaction). At that point the backend has already flipped the
 * user's status to ACTIVE; this class just notices and emits 'activated'.
 */
const { EventEmitter } = require('events');
const { MODALITIES } = require('./sensorHub');

// Matches app.core.config.Settings.rolling_window_sizes_seconds's smallest
// entry (15s) — the canonical window the backend's feature pipeline uses.
// Flushing on the same cadence means each POST maps cleanly to one window.
const FLUSH_INTERVAL_MS = 15_000;
const STATUS_POLL_INTERVAL_MS = 10_000;
const REQUIRED_FOR_ACTIVATION = ['keystroke', 'mouse', 'gui_interaction'];

class EnrollmentFlow extends EventEmitter {
  constructor(apiClient, sensorHub, userId) {
    super();
    this.api = apiClient;
    this.hub = sensorHub;
    this.userId = userId;
    this._flushTimer = null;
    this._statusTimer = null;
    this._running = false;
  }

  async start() {
    if (this._running) return;
    this._running = true;

    for (const modality of MODALITIES) {
      try {
        await this.api.startEnrollment(this.userId, modality);
      } catch (err) {
        this.emit('error', `startEnrollment(${modality}) failed: ${err.message}`);
      }
    }

    this._flushTimer = setInterval(() => this._flushAll(), FLUSH_INTERVAL_MS);
    this._statusTimer = setInterval(() => this._checkStatus(), STATUS_POLL_INTERVAL_MS);
    this._checkStatus(); // fire once immediately for a fast initial status read
  }

  stop() {
    this._running = false;
    if (this._flushTimer) clearInterval(this._flushTimer);
    if (this._statusTimer) clearInterval(this._statusTimer);
    this._flushTimer = null;
    this._statusTimer = null;
  }

  async _flushAll() {
    const windowEnd = new Date().toISOString();
    for (const modality of MODALITIES) {
      const events = this.hub.drain(modality);
      if (events.length === 0) continue;
      try {
        const result = await this.api.ingestEnrollmentEvents(
          this.userId,
          this.hub._getSessionId(),
          modality,
          events,
          windowEnd
        );
        this.emit('progress', modality, result);
      } catch (err) {
        this.emit('error', `ingestEnrollmentEvents(${modality}) failed: ${err.message}`);
      }
    }
  }

  async _checkStatus() {
    try {
      const status = await this.api.getEnrollmentStatus(this.userId);
      this.emit('status', status);
      const activated = REQUIRED_FOR_ACTIVATION.every(
        (m) => status.modalities[m] && status.modalities[m].has_active_model
      );
      if (activated) {
        this.stop();
        this.emit('activated');
      }
    } catch (err) {
      this.emit('error', `getEnrollmentStatus failed: ${err.message}`);
    }
  }
}

module.exports = { EnrollmentFlow, REQUIRED_FOR_ACTIVATION };
