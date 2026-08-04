# Behavioral Auth Sensor Shell

The Electron sensor layer for the Behavioral Biometrics Continuous
Authentication System — captures keystroke, mouse, application-usage, and
session-context behavior system-wide and feeds it to the Module 3/4 backend
over HTTP. Also includes a tray-first dashboard showing live enrollment
progress and authentication confidence.

## What this is (and isn't)

- **Is:** a sensor + dashboard. It captures behavior and calls the backend.
- **Isn't:** the enforcement layer. Screen locking, toast notifications, and
  step-up challenges all happen **server-side**
  (`app/platform/windows_control.py`, `app/services/notification_service.py`,
  driven by Module 4's `PolicyEngine`). This shell just keeps the data
  flowing and reflects the backend's decision in the tray — it never calls
  `LockWorkStation()` itself.

## Setup

```
cd electron-shell
npm install
npm start
```

`uiohook-napi` and `active-win` are native modules. If `npm install` fails
building `uiohook-napi` on Windows, install the Visual Studio Build Tools
("Desktop development with C++" workload) and retry, or run
`npx electron-rebuild` after install. Prebuilt binaries usually cover common
Node/Electron ABI combinations, so this is only needed if install fails.

On first launch:
1. Enter your backend URL (default `http://127.0.0.1:8731`) and the
   `X-Internal-Api-Key` value (same one your backend's
   `INTERNAL_API_SHARED_SECRET` env var / `Settings.resolved_internal_api_secret`
   resolves to) — click **Test & Save Connection**.
2. Enter a username. If that username doesn't exist yet in the backend
   (`GET /api/users`), the shell creates it (`POST /api/users`) before
   starting enrollment.

From there it's automatic: the shell starts all 5 enrollment sessions,
flushes buffered events every 15s (matching the backend's canonical
15-second rolling window — see `Settings.rolling_window_sizes_seconds`),
and polls `/api/enrollment/status/{user_id}` until `keystroke`, `mouse`,
and `gui_interaction` all report an active model — matching
`REQUIRED_MODALITIES_FOR_ACTIVATION` in `app/services/enrollment_engine.py`.
At that point it switches to `/api/auth/tick` on the same cadence.

## Architecture

```
src/main/
  main.js              app lifecycle, IPC, ties everything together
  config.js             persisted backend URL / API key / user_id / session_id
  apiClient.js           thin axios wrapper for every endpoint used
  eventCapture.js        global keystroke + mouse capture (uiohook-napi)
  appUsageCapture.js      foreground-app polling (active-win)
  sessionContext.js       login / idle_start / idle_end (Electron powerMonitor)
  sensorHub.js            buffers + stamps events from every source above
  enrollmentFlow.js       drives /api/enrollment/* until activation
  authLoop.js             drives /api/auth/tick once active
  tray.js                 system tray icon/menu
src/preload/preload.js    contextBridge — the only thing the renderer can call
src/renderer/             dashboard UI (setup form, progress bars, gauge, log)
```

## Running automatically at login, with no interaction

Once you finish first-time setup (connection + username), the shell:
- registers itself via `app.setLoginItemSettings({ openAtLogin: true })` so
  Windows starts it automatically at every login, and
- starts **hidden** on every launch after the first — no window pops up,
  it just runs in the tray and resumes enrollment or the auth loop using
  the config saved from before.

**This is only reliable once packaged.** In raw dev mode (`npm start`),
`setLoginItemSettings` points at `node_modules/electron/dist/electron.exe`,
which is not a stable target for an OS auto-start entry. Build a real
installer first:
```
npm run dist
```
This uses the `build` config already in `package.json` (NSIS installer for
Windows) via `electron-builder`. Install the output from `dist/`, run it
once to complete setup, and subsequent logins will start it silently.

## Known limitations (read before demoing)

- **`gui_interaction` is scoped to this app's own UI, not system-wide.**
  The backend requires `gui_interaction` for activation, but a real
  system-wide GUI-widget hook needs Windows UI Automation — a materially
  bigger build than this shell attempts. Instead, the dashboard ships a
  small "Practice Interactions" panel (button, toggle, dropdown, tabs)
  wired to feed real `gui_interaction` samples during enrollment. It's real
  signal — just narrower in scope than keystroke/mouse, which are captured
  everywhere via `uiohook-napi`. If you'd rather not rely on the practice
  panel, the one-line alternative is dropping `gui_interaction` from
  `REQUIRED_MODALITIES_FOR_ACTIVATION` in the backend.
- **Mouse move events are throttled to ~25/s**, not sent at the raw hook
  rate — the trajectory-shape features the backend computes don't need
  pixel-perfect resolution, and unthrottled would flood the API.
- **`logout` on session_context is best-effort.** It fires on Electron's
  `before-quit`, which does not fire on an abrupt process kill (task
  manager, power loss, crash). `login` is reliable (fires on shell start);
  the asymmetry is inherent to how process termination works, not a bug.
- **Tray icon is a single static asset.** The tooltip text changes with
  risk level; the icon graphic itself doesn't (would need pre-rendered
  color variants — `tray-icon-ok.png` / `-warn.png` / `-lock.png` — swapped
  in `tray.js`'s `setStatus()`).
- **Not tested against a running backend in this sandbox.** This was built
  and syntax-checked (`node --check` on every file) without network access
  to actually `npm install` the native deps or run it end-to-end. Run it
  against your local backend and tell me what breaks.

## Wire format

Every event this shell sends matches `app/schemas/events.py` on the
backend — see that file for the authoritative field-by-field contract
(`RawEvent` variants for `KeystrokeEvent`, `MouseEvent`,
`ApplicationUsageEvent`, `GuiInteractionEvent`, `SessionContextEvent`).
