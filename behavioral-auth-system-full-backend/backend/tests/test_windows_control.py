from __future__ import annotations

import sys
import types

import pytest

from app.platform.windows_control import WindowsControlModule, is_windows


def test_is_windows_false_on_this_platform():
    # This test suite runs on Linux/macOS CI; is_windows() must reflect reality.
    assert is_windows() == (sys.platform == "win32")


def test_lock_workstation_simulated_on_non_windows(monkeypatch):
    monkeypatch.setattr("app.platform.windows_control.is_windows", lambda: False)
    module = WindowsControlModule()
    result = module.lock_workstation()
    assert result.success is False
    assert result.simulated is True


def test_send_toast_notification_simulated_on_non_windows(monkeypatch):
    monkeypatch.setattr("app.platform.windows_control.is_windows", lambda: False)
    module = WindowsControlModule()
    result = module.send_toast_notification("Title", "Message")
    assert result.simulated is True


def test_register_autostart_simulated_on_non_windows(monkeypatch):
    monkeypatch.setattr("app.platform.windows_control.is_windows", lambda: False)
    module = WindowsControlModule()
    result = module.register_autostart("BBACS", "C:\\Program Files\\bbacs\\bbacs.exe")
    assert result.simulated is True


def test_unregister_autostart_simulated_on_non_windows(monkeypatch):
    monkeypatch.setattr("app.platform.windows_control.is_windows", lambda: False)
    module = WindowsControlModule()
    result = module.unregister_autostart("BBACS")
    assert result.simulated is True


def test_lock_workstation_calls_real_windows_api_when_platform_is_windows(monkeypatch):
    """
    Simulates being on Windows by faking is_windows() and injecting a fake
    `ctypes.windll.user32.LockWorkStation`, so the real-Windows code path is
    exercised (and verified to call the right API) without needing Windows.
    """
    monkeypatch.setattr("app.platform.windows_control.is_windows", lambda: True)

    calls = []

    class FakeUser32:
        def LockWorkStation(self):
            calls.append("locked")
            return 1  # non-zero = success per WinAPI convention

    fake_windll = types.SimpleNamespace(user32=FakeUser32())
    fake_ctypes = types.SimpleNamespace(windll=fake_windll)
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes)

    module = WindowsControlModule()
    result = module.lock_workstation()

    assert calls == ["locked"]
    assert result.success is True
    assert result.simulated is False


def test_lock_workstation_reports_failure_when_winapi_returns_zero(monkeypatch):
    monkeypatch.setattr("app.platform.windows_control.is_windows", lambda: True)

    class FakeUser32:
        def LockWorkStation(self):
            return 0  # zero = failure per WinAPI convention

    fake_windll = types.SimpleNamespace(user32=FakeUser32())
    fake_ctypes = types.SimpleNamespace(windll=fake_windll)
    monkeypatch.setitem(sys.modules, "ctypes", fake_ctypes)

    module = WindowsControlModule()
    result = module.lock_workstation()
    assert result.success is False
    assert result.simulated is False


def test_send_toast_notification_falls_back_when_win10toast_missing(monkeypatch):
    monkeypatch.setattr("app.platform.windows_control.is_windows", lambda: True)
    # win10toast genuinely isn't installed in this environment, so the
    # ImportError fallback path is exercised for real, not simulated.
    module = WindowsControlModule()
    result = module.send_toast_notification("Title", "Message")
    assert result.simulated is True
    assert "not installed" in result.detail
