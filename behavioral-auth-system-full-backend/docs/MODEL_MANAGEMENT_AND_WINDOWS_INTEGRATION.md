# Module 5: Model Management API + Windows Integration

## What this module contains

```
backend/app/platform/windows_control.py       LockWorkStation, toast notifications, autostart - cross-platform safe
backend/app/services/notification_service.py  Observer pattern: NotificationService (Subject) + observers
backend/app/services/authentication_engine.py Updated: _enforce_policy() now acts on WARN/STEP_UP/LOCK
backend/app/api/routers/models.py             Model versioning, retrain, rollback, restore endpoints
```

28 new tests this module (175 total project-wide), 95% coverage.

## Key design decisions

**Windows integration is cross-platform by construction, not by accident.** This backend is developed and tested on Linux, but deploys on Windows. Every OS-specific call (`ctypes.windll.user32.LockWorkStation`, `winreg` autostart registration, `win10toast` notifications) is gated behind `is_windows()` and degrades to a logged, clearly-flagged `simulated=True` result everywhere else. This isn't a test-only shim — it's the same code path a real deployment runs; only the platform check differs. Tests verify the real-Windows branch too, by monkeypatching `is_windows()` to `True` and injecting a fake `ctypes.windll.user32` module, so the actual API-call logic (not just the simulated fallback) is exercised without needing a Windows machine.

**NotificationService is a genuine Observer pattern, not just a name.** `NotificationService` (Subject) holds a list of `NotificationObserver` implementations and broadcasts every `NotificationEvent` to all of them via `publish()`. Ships with `LogObserver` (always present by default — nothing is ever silently dropped) and `WindowsToastObserver` (wraps `WindowsControlModule`). A future `WebSocketObserver` for the Live Monitoring dashboard subscribes the same way — zero changes to `AuthenticationEngine` or this module.

**Policy enforcement is now a real effect, not just a logged decision.** `AuthenticationEngine._enforce_policy()` maps each `PolicyAction` to what actually happens: ALLOW/LOG are no-ops beyond the audit row already written; WARN and STEP_UP publish a `NotificationEvent` through the observer chain; CRITICAL publishes AND calls `WindowsControlModule.lock_workstation()`. This closes the loop the spec describes end-to-end: behavior -> features -> model -> risk -> policy -> actual enforcement on the machine.

**Retrain vs. rollback vs. activate are three distinct, composable operations**, matching the spec's MODEL MANAGEMENT list (Retraining, Versioning, Backup, Restore, Rollback):
- **Retrain** (`POST /api/models/{user_id}/{modality}/retrain`) trains a brand-new version from historical feature vectors - always includes enrollment data, optionally also recent LIVE-tagged vectors (`include_live_data: true`) for an incremental-style update that folds in behavior observed since enrollment.
- **Rollback** activates the second-most-recent version (undo one step).
- **Activate** (the RESTORE operation) explicitly reactivates *any* historical version by number, not just the immediately previous one - useful if a retrain two versions ago turns out to have been the better model.

All three reuse `ModelManager`'s existing versioning logic from Module 2 (`next_version_number`, `activate`, `rollback_to_previous`) - this module only added the thin `activate_version(user_id, modality, version)` lookup-by-number helper and the HTTP layer around all of it.

## Verified

- 28/28 new tests passing.
- `WindowsControlModule`: simulated fallback on non-Windows for all four actions (lock, notify, register/unregister autostart), AND the real-Windows code path verified via injected fakes (confirms `LockWorkStation()` is actually called, confirms success/failure return codes are interpreted correctly, confirms the `win10toast`-not-installed fallback path).
- `NotificationService`: default `LogObserver` presence, multi-observer broadcast, unsubscribe correctness, `WindowsToastObserver` delegation.
- `AuthenticationEngine` enforcement: LOW risk triggers neither notification nor lock; CRITICAL triggers both a "critical" notification and exactly one `lock_workstation()` call; WARN and STEP_UP each publish their own distinctly-leveled notification without locking.
- Full HTTP round-trips for all four Model Management endpoints, including the "nothing to retrain yet" 400 path, the "only one version exists, nothing to roll back to" case, and activating a version by number (both a valid and a nonexistent one).

## Known scope boundary

The actual step-up authentication *flow* (prompting for a password/PIN re-entry when `PolicyAction.STEP_UP` fires) is a UI-level concern that belongs in the Electron frontend, not this backend engine - `_enforce_policy()` raises the notification requesting it but doesn't implement the credential-verification UI itself. Noted here rather than silently left out.

## Next module

Frontend architecture: the Electron + React shell (Enrollment Wizard, Live Monitoring, Risk Dashboard, Logs Viewer, Settings) that this entire backend has been built to serve, plus the WebSocket layer (`/api/ws/live`) for streaming live confidence/risk updates to it.
