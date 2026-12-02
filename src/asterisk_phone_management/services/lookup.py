"""Look up a phone's MAC address, extension, or caller ID from search results.

Every function here only reads configuration. None of them prompt or print.
"""

import re
from pathlib import Path

from asterisk_phone_management.core.constants import (
    CALLERID_DIRECTIVE,
    EXTENSIONS_CONF_NAME,
    SEP_PREFIX,
    SIP_CONF_NAME,
    CallForwardingDefinition,
    log,
)
from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.core.settings import get_settings
from asterisk_phone_management.schemas.models import ConfigMatch
from asterisk_phone_management.services.search import search_for_extension


def _read_xml_tag(file_path: Path, tag: str) -> str:
    """Read the text value of a tag from a phone configuration file.

    Args:
        file_path: Path to the .cnf.xml phone configuration.
        tag: Tag whose text value should be read.

    Returns:
        The stripped text inside the first matching tag, or an empty string
        if the tag is not present.

    Raises:
        AsteriskCliError: If the phone configuration cannot be read.
    """
    try:
        content = file_path.read_text(encoding="utf-8")
    except OSError as e:
        msg = f"Could not read phone config {file_path.name}: {e}"
        log.error(msg)
        raise AsteriskCliError(msg) from e

    match = re.search(
        rf"<{re.escape(tag)}>\s*([^<]*?)\s*</{re.escape(tag)}>",
        content,
    )
    return str(match.group(1)).strip() if match is not None else ""


def get_mac_from_ext(matches: list[ConfigMatch]) -> str:
    """Determine the MAC address from a list of extension matches.

    Args:
        matches: List of ConfigMatch objects.

    Returns:
        The MAC address string in uppercase.

    Raises:
        AsteriskCliError: If no MAC address can be determined.
    """
    for match in matches:
        if match.file_path.name == EXTENSIONS_CONF_NAME:
            mac_match = re.search(
                pattern=r"SIP/SEP([A-Fa-f0-9]{12})", string=match.matched_text
            )
            if mac_match:
                return str(mac_match.group(1).upper())
        elif match.file_path.name == SIP_CONF_NAME:
            mac_match = re.search(
                pattern=r"SEP([A-Fa-f0-9]{12})", string=match.matched_text
            )
            if mac_match:
                return str(mac_match.group(1).upper())
        elif match.file_path.suffixes == [".cnf", ".xml"]:
            name = _read_xml_tag(match.file_path, "name")
            if name:
                return name.upper().removeprefix(SEP_PREFIX)

    msg = "Could not determine MAC address from extension number!"
    log.error(msg)
    raise AsteriskCliError(msg)


def get_ext_from_mac(matches: list[ConfigMatch]) -> str:
    """Determine the extension from a list of MAC matches.

    Args:
        matches: List of ConfigMatch objects.

    Returns:
        The extension as a string.

    Raises:
        AsteriskCliError: If no extension can be determined.
    """
    for match in matches:
        if match.file_path.suffixes == [".cnf", ".xml"]:
            extension = _read_xml_tag(match.file_path, "featureLabel")
            if extension:
                return extension
        elif match.file_path.name == EXTENSIONS_CONF_NAME:
            ext_match = re.search(
                pattern=r"exten\s*=>\s*(\d{4})\s*,", string=match.matched_text
            )
            if ext_match:
                return str(ext_match.group(1))

    msg = "Could not determine extension from MAC address!"
    log.error(msg)
    raise AsteriskCliError(msg)


def get_caller_id_from_ext(matches: list[ConfigMatch]) -> str:
    """Determine the caller ID string from a list of extension matches.

    Args:
        matches: List of ConfigMatch objects.

    Returns:
        The caller ID string extracted from sip.conf.

    Raises:
        AsteriskCliError: If caller ID directive cannot be found.
    """
    for match in matches:
        if (
            match.file_path.name == SIP_CONF_NAME
            and match.matched_text.startswith(CALLERID_DIRECTIVE)
        ):
            return match.matched_text.removeprefix(CALLERID_DIRECTIVE)

    msg = "Could not determine caller ID from extension number!"
    log.error(msg)
    raise AsteriskCliError(msg)


def get_call_forwarding_config(user: CallForwardingDefinition) -> ConfigMatch:
    """Find the user's forwarding line in ``extensions.conf``.

    Args:
        user: The user whose extension should be located.

    Returns:
        The single config match for the user's extension.

    Raises:
        AsteriskCliError: If no match, or more than one match, is found.
    """
    extension_matches: list[ConfigMatch] = [
        match
        for match in search_for_extension(user.extension)
        if match.file_path == get_settings().extensions_conf
        and user.forwarding_number in match.matched_text
    ]

    if not extension_matches:
        msg = f"Could not find any matches for {user.name}."
        log.error(msg)
        raise AsteriskCliError(msg)

    if len(extension_matches) > 1:
        err_msg = (
            f"Multiple matches found for {user.name}. "
            "I don't know which one to edit!"
        )
        log.error(err_msg)
        for match in extension_matches:
            msg = (
                f"File: {match.file_path} ({match.line_number}): "
                f"'{match.matched_text}'"
            )
            log.error(msg)
        raise AsteriskCliError(err_msg)

    return extension_matches[0]
