'use strict';

/**
 * System-wide keystroke and mouse capture via uiohook-napi (a native
 * global input hook — this is what makes "continuous" authentication
 * possible: it captures input across every application, not just inside
 * this Electron window).
 *
 * Privacy: matches the contract documented in the backend's
 * app/schemas/events.py — key identity is classified into a coarse
 * key_category ('letter' | 'digit' | 'space' | 'backspace' | 'enter' |
 * 'other') here, in this process, before anything is sent anywhere. The
 * literal character typed is never captured, stored, or transmitted.
 */
const { EventEmitter } = require('events');
const { uIOhook, UiohookKey } = require('uiohook-napi');

// Build letter/digit lookup tables dynamically from whatever UiohookKey
// constants this installed version exposes, rather than hardcoding raw
// platform keycodes that could drift between uiohook-napi releases.
function buildKeyClassifier() {
  const letterCodes = new Set();
  const digitCodes = new Set();
  const namedCodes = {}; // lowercase name -> code

  for (const [name, code] of Object.entries(UiohookKey)) {
    namedCodes[name.toLowerCase()] = code;
    if (/^[A-Z]$/.test(name)) letterCodes.add(code);
    if (/^[0-9]$/.test(name)) digitCodes.add(code);
    if (/^Digit[0-9]$/.test(name)) digitCodes.add(code); // alt naming, if present
  }

  const backspaceCode = namedCodes['backspace'];
  const deleteCode = namedCodes['delete'];
  const enterCode = namedCodes['enter'] ?? namedCodes['return'];
  const spaceCode = namedCodes['space'];

  return function classify(keycode) {
    if (keycode === backspaceCode || keycode === deleteCode) {
      return { key_category: 'backspace', is_error_correction: true };
    }
    if (keycode === enterCode) return { key_category: 'enter', is_error_correction: false };
    if (keycode === spaceCode) return { key_category: 'space', is_error_correction: false };
    if (letterCodes.has(keycode)) return { key_category: 'letter', is_error_correction: false };
    if (digitCodes.has(keycode)) return { key_category: 'digit', is_error_correction: false };
    return { key_category: 'other', is_error_correction: false };
  };
}

const MOUSE_BUTTON_NAMES = { 1: 'left', 2: 'right', 3: 'middle' };
// uiohook fires mousemove continuously; sending every pixel would flood the
// backend and dwarf the actual signal. Throttle to a sample every 40ms
// (~25/s), which is more than enough resolution for the trajectory-shape
// features MouseFeatureExtractor computes server-side.
const MOVE_THROTTLE_MS = 40;

class EventCapture extends EventEmitter {
  constructor() {
    super();
    this._classify = buildKeyClassifier();
    this._lastMoveEmit = 0;
    this._dragging = false;
    this._started = false;
  }

  start() {
    if (this._started) return;
    this._started = true;

    uIOhook.on('keydown', (e) => this._onKey('key_down', e));
    uIOhook.on('keyup', (e) => this._onKey('key_up', e));
    uIOhook.on('mousedown', (e) => this._onMouseDown(e));
    uIOhook.on('mouseup', (e) => this._onMouseUp(e));
    uIOhook.on('mousemove', (e) => this._onMouseMove(e));
    uIOhook.on('wheel', (e) => this._onWheel(e));

    uIOhook.start();
  }

  stop() {
    if (!this._started) return;
    this._started = false;
    uIOhook.stop();
    uIOhook.removeAllListeners();
  }

  _emitEvent(payload) {
    this.emit('event', { timestamp: new Date().toISOString(), ...payload });
  }

  _onKey(eventType, e) {
    const { key_category, is_error_correction } = this._classify(e.keycode);
    this._emitEvent({
      modality: 'keystroke',
      event_type: eventType,
      key_category,
      is_error_correction,
    });
  }

  _onMouseMove(e) {
    const now = Date.now();
    if (now - this._lastMoveEmit < MOVE_THROTTLE_MS) return;
    this._lastMoveEmit = now;

    if (this._mouseDown && !this._dragging) {
      this._dragging = true;
      this._emitEvent({ modality: 'mouse', event_type: 'drag_start', x: e.x, y: e.y });
    }
    this._emitEvent({ modality: 'mouse', event_type: 'move', x: e.x, y: e.y });
  }

  _onMouseDown(e) {
    this._mouseDown = true;
    this._emitEvent({
      modality: 'mouse',
      event_type: 'click_down',
      x: e.x,
      y: e.y,
      button: MOUSE_BUTTON_NAMES[e.button] || 'left',
    });
  }

  _onMouseUp(e) {
    this._mouseDown = false;
    if (this._dragging) {
      this._dragging = false;
      this._emitEvent({ modality: 'mouse', event_type: 'drag_end', x: e.x, y: e.y });
    }
    this._emitEvent({
      modality: 'mouse',
      event_type: 'click_up',
      x: e.x,
      y: e.y,
      button: MOUSE_BUTTON_NAMES[e.button] || 'left',
    });
  }

  _onWheel(e) {
    this._emitEvent({
      modality: 'mouse',
      event_type: 'scroll',
      x: e.x,
      y: e.y,
      scroll_delta: e.rotation ?? e.amount ?? 0,
    });
  }
}

module.exports = { EventCapture };
