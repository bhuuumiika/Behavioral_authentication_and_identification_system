'use strict';

/**
 * Single collection point for every modality this shell can produce:
 * keystroke + mouse (EventCapture, global via uiohook), application_usage
 * (AppUsageCapture, polled), session_context (SessionContextCapture), and
 * gui_interaction (fed in from the renderer via IPC — see below).
 *
 * KNOWN SCOPE LIMITATION — gui_interaction: the backend's
 * REQUIRED_MODALITIES_FOR_ACTIVATION includes gui_interaction, but there is
 * no system-wide GUI-widget hook in this MVP (that would need Windows UI
 * Automation, a materially larger undertaking). Instead, gui_interaction
 * events are captured only from this shell's OWN dashboard/enrollment UI —
 * see src/renderer for a small set of practice widgets (tabs, toggles,
 * buttons) built specifically so enrollment can reach its gui_interaction
 * sample target. This is real signal (it's really the user, really
 * interacting with real widgets) but a narrower behavioral sample than the
 * other system-wide modalities. Call ipcRenderer.send('gui-interaction', {...})
 * from renderer code to feed it in; see preload.js for the exposed API.
 */
const { EventEmitter } = require('events');
const { EventCapture } = require('./eventCapture');
const { AppUsageCapture } = require('./appUsageCapture');
const { SessionContextCapture } = require('./sessionContext');

const MODALITIES = ['keystroke', 'mouse', 'application_usage', 'session_context', 'gui_interaction'];

class SensorHub extends EventEmitter {
  constructor(getUserId, getSessionId) {
    super();
    this._getUserId = getUserId;
    this._getSessionId = getSessionId;
    this._buffers = Object.fromEntries(MODALITIES.map((m) => [m, []]));

    this._eventCapture = new EventCapture();
    this._appUsage = new AppUsageCapture();
    this._sessionContext = new SessionContextCapture();

    this._eventCapture.on('event', (e) => this._buffer(e));
    this._appUsage.on('event', (e) => this._buffer(e));
    this._sessionContext.on('event', (e) => this._buffer(e));
  }

  start() {
    this._eventCapture.start();
    this._appUsage.start();
    this._sessionContext.start();
  }

  stop() {
    this._eventCapture.stop();
    this._appUsage.stop();
    this._sessionContext.stop(true);
  }

  /** Called from the IPC handler wired to the renderer's practice-widget interactions. */
  ingestGuiInteraction(partialEvent) {
    this._buffer({
      timestamp: new Date().toISOString(),
      modality: 'gui_interaction',
      input_device: 'mouse',
      monitor_index: 0,
      ...partialEvent,
    });
  }

  _buffer(event) {
    const stamped = {
      ...event,
      user_id: this._getUserId(),
      session_id: this._getSessionId(),
    };
    this._buffers[event.modality].push(stamped);
    this.emit('buffered', event.modality, this._buffers[event.modality].length);
  }

  /** Returns and clears everything buffered for one modality. */
  drain(modality) {
    const events = this._buffers[modality];
    this._buffers[modality] = [];
    return events;
  }

  counts() {
    return Object.fromEntries(MODALITIES.map((m) => [m, this._buffers[m].length]));
  }
}

module.exports = { SensorHub, MODALITIES };
