"""
Windows Control Module.

Wraps the actual OS-level enforcement actions the spec's WINDOWS INTEGRATION
section calls for: `LockWorkStation()`, toast notifications, and autostart
registration. This is the ONLY module in the system that touches
Windows-specific APIs (`ctypes.windll`, `winreg`) — everything upstream
(`AuthenticationEngine`, `PolicyEngine`) works purely in terms of
`PolicyAction` enum values and has no OS dependency at all.

Cross-platform by design, not by accident: this backend is developed and
CI-tested on Linux/macOS as well as deployed on Windows. Every OS call is
guarded by `is_windows()` and degrades to a logged no-op (returning
`success=False, simulated=True` in the result) on non-Windows platforms,
so the exact same code path is exercised in tests everywhere — only the
real `ctypes`/`winreg` calls are platform-gated.
"""
from __future__ import annotations

import logging
import platform
from dataclasses import dataclass

logger = logging.getLogger(__name__)


def is_windows() -> bool:
    return platform.system() == "Windows"


@dataclass
class ControlActionResult:
    success: bool
    simulated: bool
    detail: str


class WindowsControlModule:
    """
    Direct OS-level actions. Each method is safe to call on any platform:
    on Windows it performs the real action; elsewhere it logs what *would*
    have happened and returns `simulated=True` so callers/tests can assert
    on intent without needing a Windows machine.
    """

    def lock_workstation(self) -> ControlActionResult:
        """Immediately locks the workstation — the CRITICAL risk enforcement action."""
        if not is_windows():
            logger.warning("lock_workstation() called on non-Windows platform — simulated only.")
            return ControlActionResult(
                success=False, simulated=True, detail="Not running on Windows; lock simulated."
            )

        import ctypes  # local import: only resolved/executed on Windows

        result = ctypes.windll.user32.LockWorkStation()
        success = bool(result)
        return ControlActionResult(
            success=success,
            simulated=False,
            detail="LockWorkStation() succeeded." if success else "LockWorkStation() returned failure.",
        )

    def send_toast_notification(self, title: str, message: str) -> ControlActionResult:
        """Best-effort native Windows toast notification."""
        if not is_windows():
            logger.info("Notification (simulated, non-Windows): %s - %s", title, message)
            return ControlActionResult(
                success=False, simulated=True, detail="Not running on Windows; notification simulated."
            )

        try:
            # win10toast is an optional dependency, only required on Windows deployments.
            from win10toast import ToastNotifier  # type: ignore[import-not-found]

            ToastNotifier().show_toast(title, message, duration=8, threaded=True)
            return ControlActionResult(success=True, simulated=False, detail="Toast notification shown.")
        except ImportError:
            logger.warning(
                "win10toast is not installed; falling back to logging the notification instead."
            )
            logger.info("Notification: %s - %s", title, message)
            return ControlActionResult(
                success=False, simulated=True, detail="win10toast not installed; notification logged only."
            )

    def register_autostart(self, app_name: str, executable_path: str) -> ControlActionResult:
        """Adds a HKEY_CURRENT_USER Run-key entry so the app starts on login."""
        if not is_windows():
            logger.info(
                "register_autostart(%s) called on non-Windows platform — simulated only.", app_name
            )
            return ControlActionResult(
                success=False, simulated=True, detail="Not running on Windows; autostart simulated."
            )

        import winreg  # local import: only resolved/executed on Windows

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        )
        try:
            winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, executable_path)
        finally:
            winreg.CloseKey(key)
        return ControlActionResult(success=True, simulated=False, detail="Autostart registry key set.")

    def unregister_autostart(self, app_name: str) -> ControlActionResult:
        if not is_windows():
            return ControlActionResult(
                success=False, simulated=True, detail="Not running on Windows; no-op."
            )

        import winreg

        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            )
            try:
                winreg.DeleteValue(key, app_name)
            finally:
                winreg.CloseKey(key)
            return ControlActionResult(success=True, simulated=False, detail="Autostart entry removed.")
        except FileNotFoundError:
            return ControlActionResult(success=True, simulated=False, detail="No autostart entry existed.")
