"""Configuration file search utilities for extensions and MAC addresses."""

import re
from collections.abc import Callable, Iterable
from pathlib import Path

from asterisk_phone_management.core.constants import (
    CALLERID_DIRECTIVE,
    SEP_PREFIX,
    VOICEMAIL_CONF_NAME,
    log,
)
from asterisk_phone_management.core.settings import get_settings
from asterisk_phone_management.core.validators import normalize_mac_addr
from asterisk_phone_management.schemas.models import ConfigMatch

# Matches the mailbox number and the PIN field of a voicemail.conf entry.
_VM_PIN_RE = re.compile(r"^(\s*\d+\s*=>?\s*)[^,]*")

# Matches each device dialed by an extensions.conf line.
_DIAL_DEVICE_RE = re.compile(r"SIP/(S[EI]P[0-9A-F]{12})", re.IGNORECASE)
_DIAL_LINE_RE = re.compile(r"^exten\s*=>\s*(\d{4})\s*,.*\bDial\(")


def extension_line_re(extension: str) -> re.Pattern[str]:
    """Build a pattern for dialplan lines that belong to one extension.

    Matches ``exten => 1001,`` with any spacing around ``=>`` and before the
    comma, so ``1001`` never matches ``10012``.

    Args:
        extension: The extension number.

    Returns:
        A compiled pattern to use with ``search``.
    """
    return re.compile(rf"^\s*exten\s*=>\s*{re.escape(extension)}\s*,")


def voicemail_line_re(extension: str) -> re.Pattern[str]:
    """Build a pattern for the voicemail.conf mailbox line of one extension.

    Matches ``1001 = ...`` or ``1001 => ...`` with any spacing, so ``1001``
    never matches ``10012``. Commented-out lines (``;1001 => ...``) don't
    match.

    Args:
        extension: The mailbox number.

    Returns:
        A compiled pattern to use with ``search``.
    """
    return re.compile(rf"^\s*{re.escape(extension)}\s*=")


# Type alias for callable rules to match lines during config file scanning.
MatchRule = Callable[[str, str], bool]


def _redact_for_log(match: ConfigMatch) -> str:
    """Return a match's text with any voicemail PIN masked for logging.

    Args:
        match: The match to prepare for logging.

    Returns:
        The matched text, with the PIN replaced with ``****`` for
        voicemail.conf entries.
    """
    if match.file_path.name == VOICEMAIL_CONF_NAME:
        return _VM_PIN_RE.sub(r"\g<1>****", match.matched_text)
    return match.matched_text


def _is_sip_ext_match(line_text: str, extension: str) -> bool:
    """Check if a sip.conf line contains an extension reference.

    Args:
        line_text: Line contents.
        extension: Target extension string.

    Returns:
        True if matching, False otherwise.
    """
    return f"<{extension}>" in line_text


def _is_extensions_ext_match(line_text: str, extension: str) -> bool:
    """Check if an extensions.conf line defines the extension.

    Args:
        line_text: Line contents.
        extension: Target extension string.

    Returns:
        True if matching, False otherwise.
    """
    return extension_line_re(extension).search(line_text) is not None


def _is_voicemail_ext_match(line_text: str, extension: str) -> bool:
    """Check if a voicemail.conf line defines the extension mailbox.

    Args:
        line_text: Line contents.
        extension: Target extension string.

    Returns:
        True if matching, False otherwise.
    """
    return voicemail_line_re(extension).search(line_text) is not None


def _is_sip_mac_match(line_text: str, mac_address: str) -> bool:
    """Check if a sip.conf line defines a device section for a MAC address.

    Args:
        line_text: Line contents.
        mac_address: Target MAC address string.

    Returns:
        True if matching, False otherwise.
    """
    return f"[SEP{mac_address}]".upper() in line_text.upper()


def _is_extensions_mac_match(line_text: str, mac_address: str) -> bool:
    """Check if an extensions.conf line references a device SIP channel.

    Args:
        line_text: Line contents.
        mac_address: Target MAC address string.

    Returns:
        True if matching, False otherwise.
    """
    return f"SIP/SEP{mac_address}".upper() in line_text.upper()


def _is_caller_id_match(line_text: str, caller_id: str) -> bool:
    """Check if a line contains a caller ID match.

    Args:
        line_text: Line contents.
        caller_id: Target caller ID string.

    Returns:
        True if the line contains a matching caller ID False otherwise.
    """
    lower_line: str = line_text.lower()
    lower_caller_id: str = caller_id.lower()

    return (
        lower_line.startswith(CALLERID_DIRECTIVE)
        and lower_caller_id in lower_line
    )


def _log_and_collect_matches(
    matches: Iterable[ConfigMatch],
) -> list[ConfigMatch]:
    """Log each match found and report how many were logged.

    Args:
        matches: Matches to log.

    Returns:
        A list of ConfigMatch objects.
    """
    collected: list[ConfigMatch] = []
    for match in matches:
        log.info(
            "[bold green]Match Found[/bold green] in %s (Line %d): %s",
            match.file_path.name,
            match.line_number,
            _redact_for_log(match),
        )
        collected.append(match)
    return collected


def _scan_file(
    file_path: Path,
    predicate: Callable[[str], bool],
) -> Iterable[ConfigMatch]:
    """Scan a text file and yield lines accepted by a predicate.

    Args:
        file_path: Path to the file to scan.
        predicate: Function returning True when a line should be included.

    Yields:
        ConfigMatch: Information about each matching line.
    """
    with file_path.open(mode="r", encoding="utf-8") as current_file:
        for line_number, line_text in enumerate(
            iterable=current_file, start=1
        ):
            stripped: str = line_text.strip()
            if predicate(stripped):
                yield ConfigMatch(
                    file_path=file_path,
                    line_number=line_number,
                    matched_text=stripped,
                )


def search_for_extension(extension: str) -> list[ConfigMatch]:
    """Search all config and XML files for a given extension.

    Args:
        extension: The extension to search for.

    Returns:
        List of ConfigMatch dataclasses representing matches found.
    """
    scan_tasks: list[tuple[Path, MatchRule]] = [
        (get_settings().sip_conf, _is_sip_ext_match),
        (get_settings().extensions_conf, _is_extensions_ext_match),
        (get_settings().voicemail_conf, _is_voicemail_ext_match),
    ]

    all_matches: list[ConfigMatch] = []

    for file_path, match_rule in scan_tasks:
        if not file_path.exists():
            continue

        found = _scan_file(
            file_path,
            lambda line, rule=match_rule: rule(line, extension),
        )
        all_matches.extend(_log_and_collect_matches(found))

    xml_needle: str = f"<featureLabel>{extension}</featureLabel>"

    for file in get_settings().tftpboot.glob("*.cnf.xml"):
        found = _scan_file(
            file_path=file, predicate=lambda line: xml_needle in line
        )
        all_matches.extend(_log_and_collect_matches(found))

    if not all_matches:
        log.warning(
            "No references to extension %s were found in the config file.",
            extension,
        )

    return all_matches


def search_for_mac_address(mac_address: str) -> list[ConfigMatch]:
    """Search all config and XML files for a given MAC address.

    Args:
        mac_address: MAC address to search for. Can be in any accepted format.

    Returns:
        List of ConfigMatch dataclasses representing matches found.
    """
    mac_address = normalize_mac_addr(mac_address)
    scan_tasks: list[tuple[Path, MatchRule]] = [
        (get_settings().sip_conf, _is_sip_mac_match),
        (get_settings().extensions_conf, _is_extensions_mac_match),
    ]

    all_matches: list[ConfigMatch] = []

    for file_path, match_rule in scan_tasks:
        if not file_path.exists():
            continue
        found = _scan_file(
            file_path, lambda line, rule=match_rule: rule(line, mac_address)
        )
        all_matches.extend(_log_and_collect_matches(found))

    xml_needle: str = f"<name>{SEP_PREFIX}{mac_address}</name>".upper()

    for file in get_settings().tftpboot.glob("*.cnf.xml"):
        found = _scan_file(
            file_path=file, predicate=lambda line: xml_needle in line.upper()
        )
        all_matches.extend(_log_and_collect_matches(found))

    if not all_matches:
        msg = (
            f"No reference to MAC address {mac_address}"
            " found in the config files."
        )
        log.warning(msg)

    return all_matches


def search_for_caller_id(caller_id: str) -> list[ConfigMatch]:
    """Search sip.conf for a given caller ID.

    Args:
        caller_id: The caller ID to search for.

    Returns:
        List of ConfigMatch dataclasses representing matches found or an
        empty list if SIP_CONF does not exist.
    """
    sip_conf = get_settings().sip_conf

    if not sip_conf.exists():
        return []

    matches = _scan_file(
        sip_conf, lambda line: _is_caller_id_match(line, caller_id)
    )

    return _log_and_collect_matches(matches)


def map_devices_to_extensions() -> dict[str, str]:
    """Map each dialded device to its extension.

    Returns:
        Device names, such as SEP5CE17611705A, mapped to the first
        extension that dials them.
    """
    extensions: dict[str, str] = {}
    matches = _scan_file(
        get_settings().extensions_conf,
        lambda line: _DIAL_LINE_RE.match(line) is not None,
    )

    for match in matches:
        line = match.matched_text.split(";")[0]
        dial_line = _DIAL_LINE_RE.match(line)
        if not dial_line:
            continue
        for device in _DIAL_DEVICE_RE.findall(line):
            extensions.setdefault(device.upper(), dial_line[1])

    return extensions
