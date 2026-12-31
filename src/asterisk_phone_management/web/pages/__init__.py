"""Pages package for Asterisk Phone Management web interface."""

from asterisk_phone_management.web.pages import (
    add_phone,
    edit_caller_id,
    home,
    reboot_phone,
    search,
    toggle_call_forwarding,
    voicemail_reset,
)

__all__: list[str] = [
    "add_phone",
    "edit_caller_id",
    "home",
    "reboot_phone",
    "search",
    "toggle_call_forwarding",
    "voicemail_reset",
]
