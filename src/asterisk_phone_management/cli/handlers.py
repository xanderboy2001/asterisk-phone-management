"""CLI handler functions for processing user menu selections."""

from typing import Literal

import questionary

from asterisk_phone_management.cli.prompts import (
    ask,
    prompt_search_method,
    prompt_select_call_forwarding_definition,
    prompt_select_caller_id,
    prompt_use_voicemail,
    read_caller_id,
    read_email,
    read_extension,
    read_mac_addr,
    read_name,
    read_new_password,
    read_search_query,
)
from asterisk_phone_management.cli.views import print_phone_table
from asterisk_phone_management.core.constants import (
    CALLERID_DIRECTIVE,
    SEARCH_BY_EXTENSION,
    SEARCH_BY_MAC,
    SIP_CONF_NAME,
    log,
)
from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
)
from asterisk_phone_management.schemas.models import (
    ConfigMatch,
    Phone,
    Voicemail,
)
from asterisk_phone_management.services.call_forwarding import (
    forwarding_enabled,
    toggle_call_forwarding,
)
from asterisk_phone_management.services.caller_id import edit_caller_id
from asterisk_phone_management.services.device_actions import reboot_phone
from asterisk_phone_management.services.provisioning import (
    register_phone,
    remove_phone,
    replace_phone,
    resolve_phone,
)
from asterisk_phone_management.services.search import (
    search_for_caller_id,
    search_for_extension,
    search_for_mac_address,
)
from asterisk_phone_management.services.voicemail import reset_vm_password


def handle_search_for_extension() -> None:
    """Prompt the user for an extension and search configuration files."""
    ext: str = read_extension()
    search_for_extension(ext)


def handle_search_for_mac_address() -> None:
    """Prompt the user for a MAC address and search configuration files."""
    mac: str = read_mac_addr()
    search_for_mac_address(mac)


def handle_search_for_caller_id() -> None:
    """Prompt the user for a caller ID and search configuration files."""
    caller_id: str = read_search_query()
    search_for_caller_id(caller_id)


def handle_register_phone() -> None:
    """Prompt user for extension and MAC address, then register a new phone."""
    extension: str = read_extension()
    mac_address: str = read_mac_addr()
    callerid: str = read_caller_id(extension)
    phone = Phone(
        extension=extension, mac_address=mac_address, caller_id=callerid
    )
    voicemail = None

    if prompt_use_voicemail():
        voicemail = Voicemail(name=read_name(), email=read_email())

    print_phone_table(phone, voicemail)
    should_continue: bool = ask(
        questionary.confirm(
            message="Are you sure you wish to register this phone?",
            default=True,
        ),
        bool,
    )

    if not should_continue:
        log.info("Phone registration cancelled.")
        return

    register_phone(phone, voicemail)


def _resolve_search_key(search_method: str) -> str | None:
    """Resolve the search key based on the search method.

    Args:
        search_method: Either "ext" or "mac" to determine which
            input prompt to use.

    Returns:
        The validated search key string, or None if the search
            method is invalid.
    """
    if search_method == SEARCH_BY_EXTENSION:
        return read_extension()
    if search_method == SEARCH_BY_MAC:
        return read_mac_addr()

    return None


def handle_remove_phone() -> None:
    """Prompt for search method and key, then remove a phone."""
    search_method = prompt_search_method()
    search_key = _resolve_search_key(search_method)
    if search_key is None:
        return
    phone: Phone = resolve_phone(search_method, search_key)
    print_phone_table(phone)

    confirmed: bool = ask(
        questionary.confirm(
            message="Are you sure you wish to delete/deregister this phone?",
            default=False,
        ),
        bool,
    )

    if not confirmed:
        log.error("Phone removal cancelled.")
        return

    remove_phone(phone)


def handle_replace_phone() -> None:
    """Prompt for search method and key, then replace phone."""
    search_method = prompt_search_method()
    search_key = _resolve_search_key(search_method)
    if search_key is None:
        return

    phone: Phone = resolve_phone(search_method, search_key)
    print_phone_table(phone)

    new_mac_address: str = read_mac_addr()

    confirmed: bool = ask(
        questionary.confirm(
            message=(
                f"Replace phone {phone.mac_address} for extension "
                f"{phone.extension} with {new_mac_address}?"
            ),
            default=False,
        ),
        bool,
    )

    if not confirmed:
        log.error("Phone replacement cancelled.")
        return

    replace_phone(phone, new_mac_address)


def handle_reset_vm_password() -> None:
    """Prompt for extension and new password, then reset voicemail password."""
    extension = read_extension()
    new_pin = read_new_password(extension)
    reset_vm_password(extension, new_pin)


def handle_reboot_phone() -> None:
    """Prompt for an extension and send reboot signal to phone."""
    ext: str = read_extension()
    reboot_phone(ext)


def handle_edit_caller_id() -> None:
    """Prompt for extension and caller ID, then edit matching entries.

    Raises:
        AsteriskCliError: If no matches are found.
    """
    extension: str = read_extension()
    new_caller_id: str = read_caller_id(extension)

    extension_matches: list[ConfigMatch] = search_for_extension(extension)

    if not extension_matches:
        msg = f"No matches found for {extension}"
        log.error(msg)
        raise AsteriskCliError(msg)

    caller_id_matches: list[ConfigMatch] = [
        match
        for match in extension_matches
        if match.file_path.name == SIP_CONF_NAME
        and match.matched_text.startswith(CALLERID_DIRECTIVE)
    ]
    if not caller_id_matches:
        msg = f"No caller ID(s) found for {extension}"
        log.error(msg)
        raise AsteriskCliError(msg)

    if len(caller_id_matches) == 1:
        targets = caller_id_matches
    else:
        targets = prompt_select_caller_id(caller_id_matches)

    edit_caller_id(targets, new_caller_id)


def handle_toggle_call_forwarding() -> None:
    """Prompt operator to select a user and toggle their call forwarding."""
    user = prompt_select_call_forwarding_definition()
    action: Literal["enable", "disable"]

    if forwarding_enabled(user):
        msg = "Call forwarding is enabled. Would you like to disable it?"
        action = "disable"
    else:
        msg = "Call forwarding is disabled. Would you like to enable it?"
        action = "enable"

    should_continue = questionary.confirm(msg).ask()

    if should_continue:
        toggle_call_forwarding(user, action)
    else:
        log.warning("User cancelled operation.")
