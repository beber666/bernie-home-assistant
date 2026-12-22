"""Constants for the Bernie Link integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "bernie_link"

DEFAULT_PORT: Final = 46490
CONF_CODE: Final = "code"

# Bernie Link is polled every 5 s, every second while a job is running or waiting.
SCAN_INTERVAL_IDLE: Final = timedelta(seconds=5)
SCAN_INTERVAL_JOB: Final = timedelta(seconds=1)

# Name shown by Bernie Link in its activity log and pending requests.
CLIENT_NAME: Final = "Home Assistant"

EVENT_JOB_FINISHED: Final = "bernie_link_job_finished"
EVENT_ALARM: Final = "bernie_link_alarm"

# Repair issue asking the user to confirm a resume request (one per config entry).
ISSUE_CONFIRM_RESUME: Final = "confirm_resume"

# Laser states reported by Bernie Link (GRBL states), plus "disconnected".
LASER_STATES: Final = [
    "disconnected",
    "unknown",
    "idle",
    "run",
    "hold",
    "jog",
    "alarm",
    "door",
    "check",
    "home",
    "sleep",
]
