"""
Raw behavioral event schemas.

These are the wire format sent by the Electron sensor layer over
`POST /api/events/batch` (built in the API module). They are intentionally
thin and modality-specific — feature extraction (app/features/) is what
turns batches of these into the numeric FeatureVector rows persisted by
Module 1's repositories.

Per the DATA STORAGE STRATEGY, instances of these models are held only in
memory for the duration of a processing window; they are never written to
the database directly (see `RawEventArchive` for the opt-in Research Mode
exception, populated only from anonymized summaries of these events).
"""
from __future__ import annotations

import datetime as dt
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class BaseEvent(BaseModel):
    """Common fields every raw behavioral event carries."""

    user_id: int
    session_id: str
    timestamp: dt.datetime


# --------------------------------------------------------------------------
# 1. Keystroke Dynamics
# --------------------------------------------------------------------------
class KeyEventType(str, Enum):
    KEY_DOWN = "key_down"
    KEY_UP = "key_up"


class KeystrokeEvent(BaseEvent):
    """One raw key transition. Key identity is hashed/categorized upstream in
    Electron (e.g. 'letter', 'digit', 'backspace', 'space') — never the literal
    character — so extracted features never encode typed content."""

    modality: Literal["keystroke"] = "keystroke"
    event_type: KeyEventType
    key_category: str = Field(description="e.g. 'letter', 'digit', 'space', 'backspace', 'enter'")
    is_error_correction: bool = Field(
        default=False, description="True if this is a backspace/delete used to correct a typo"
    )


# --------------------------------------------------------------------------
# 2. Mouse Dynamics
# --------------------------------------------------------------------------
class MouseEventType(str, Enum):
    MOVE = "move"
    CLICK_DOWN = "click_down"
    CLICK_UP = "click_up"
    DRAG_START = "drag_start"
    DRAG_END = "drag_end"
    SCROLL = "scroll"


class MouseEvent(BaseEvent):
    modality: Literal["mouse"] = "mouse"
    event_type: MouseEventType
    x: float
    y: float
    button: str | None = Field(default=None, description="'left' | 'right' | 'middle', for clicks")
    scroll_delta: float | None = Field(default=None, description="Signed scroll amount, for scroll events")


# --------------------------------------------------------------------------
# 3. Application Usage
# --------------------------------------------------------------------------
class ApplicationUsageEvent(BaseEvent):
    modality: Literal["application_usage"] = "application_usage"
    application_name: str
    window_title_hash: str | None = Field(
        default=None, description="Hash of window title, never the raw title, to avoid content leakage"
    )
    event_type: Literal["foreground_gain", "foreground_lose"] = "foreground_gain"


# --------------------------------------------------------------------------
# 4. Session Context
# --------------------------------------------------------------------------
class SessionContextEvent(BaseEvent):
    modality: Literal["session_context"] = "session_context"
    event_type: Literal["login", "logout", "idle_start", "idle_end", "interruption"] = "login"


# --------------------------------------------------------------------------
# 5. Widget / GUI Interaction Biometrics
# --------------------------------------------------------------------------
class GuiInteractionEventType(str, Enum):
    BUTTON_CLICK = "button_click"
    DOUBLE_CLICK = "double_click"
    CHECKBOX_TOGGLE = "checkbox_toggle"
    RADIO_SELECT = "radio_select"
    DROPDOWN_OPEN = "dropdown_open"
    DROPDOWN_SELECT = "dropdown_select"
    MENU_NAVIGATE = "menu_navigate"
    CONTEXT_MENU_OPEN = "context_menu_open"
    TOOLBAR_USE = "toolbar_use"
    TAB_SWITCH = "tab_switch"
    WINDOW_SWITCH = "window_switch"
    WINDOW_RESIZE = "window_resize"
    WINDOW_MAXIMIZE = "window_maximize"
    WINDOW_MINIMIZE = "window_minimize"
    WINDOW_SNAP = "window_snap"
    SCROLLBAR_USE = "scrollbar_use"
    SLIDER_DRAG = "slider_drag"
    SEARCH_BAR_USE = "search_bar_use"
    FORM_FIELD_FOCUS = "form_field_focus"
    NAVIGATION = "navigation"
    FILE_EXPLORER_NAV = "file_explorer_nav"
    DESKTOP_ICON_USE = "desktop_icon_use"
    NOTIFICATION_INTERACT = "notification_interact"
    TASKBAR_INTERACT = "taskbar_interact"
    START_MENU_USE = "start_menu_use"
    RIGHT_CLICK = "right_click"


class GuiInteractionEvent(BaseEvent):
    """
    A single GUI widget interaction. `widget_id` is an opaque, app-scoped
    identifier (e.g. 'settings.save_button') used to build the widget
    transition graph — never free text content of the widget.
    """

    modality: Literal["gui_interaction"] = "gui_interaction"
    event_type: GuiInteractionEventType
    widget_id: str
    input_device: Literal["mouse", "keyboard", "touch"] = "mouse"
    monitor_index: int = 0
    decision_time_ms: float | None = Field(
        default=None, description="Time between widget becoming visible/focused and interaction"
    )


RawEvent = (
    KeystrokeEvent | MouseEvent | ApplicationUsageEvent | SessionContextEvent | GuiInteractionEvent
)


class EventBatch(BaseModel):
    """The payload shape POSTed by the Electron sensor layer."""

    user_id: int
    session_id: str
    events: list[KeystrokeEvent | MouseEvent | ApplicationUsageEvent | SessionContextEvent | GuiInteractionEvent]
