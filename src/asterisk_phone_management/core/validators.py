"""Validation functions for extensions, MAC addresses, emails, and PINs."""

import re

from asterisk_phone_management.core.constants import (
    EXTENSION_LENGTH,
    MAC_ADDRESS_LENGTH,
    MAX_CALLER_ID_LENGTH,
    MINIMUM_VM_PASSWORD_LENGTH,
)
from asterisk_phone_management.core.exceptions import AsteriskCliError

_EMAIL_PARTS_COUNT: int = 2
_MAX_DOMAIN_LENGTH: int = 253
_MIN_DOMAIN_LABELS: int = 2

_LABEL_REGEX = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
_TLD_REGEX = re.compile(r"^[a-zA-Z]{2,}$")
_MAC_SEPARATORS = re.compile(r"[:\-.]")

# characters that would end the current config line or start a comment.
_LINE_BREAKING_CHARS: frozenset[str] = frozenset("\r\n\x00;")
# voicemail.conf also uses commas and pipes as field separators.
_VM_FIELD_FORBIDDEN_CHARS: frozenset[str] = _LINE_BREAKING_CHARS | {",", "|"}


def validate_extension(extension: str) -> bool | str:
    """Check whether a given extension is valid.

    Args:
        extension: The extension to validate.

    Returns:
        True if extension is valid, otherwise an error message.
    """
    if not extension:
        return "Extension cannot be empty."
    if len(extension) != EXTENSION_LENGTH or not extension.isdigit():
        return f"Extension must be {EXTENSION_LENGTH} digits."

    return True


def validate_caller_id(caller_id: str) -> bool | str:
    """Check that a caller ID is safe to write to sip.conf.

    Args:
        caller_id: The caller ID value to validate.

    Returns:
        True if the caller ID is valid, otherwise an error message.
    """
    if not caller_id.strip():
        return "Caller ID cannot be empty."
    if any(char in _LINE_BREAKING_CHARS for char in caller_id):
        return "Caller ID cannot contain line breaks or semicolons."
    if len(caller_id) > MAX_CALLER_ID_LENGTH:
        return f"Caller ID must be at most {MAX_CALLER_ID_LENGTH} characters."
    return True


def validate_vm_field(value: str) -> bool | str:
    """Check that a value is safe to write as a voicemail.conf field.

    Args:
        value: The voicemail name or email to validate.

    Returns:
        True if the value is valid, otherwise an error message.
    """
    if any(char in _VM_FIELD_FORBIDDEN_CHARS for char in value):
        return (
            "Value cannot contain line breaks, semicolons, commas, or pipes."
        )
    return True


# Validators intentionally return True for success or a string error message.
def ensure_valid(result: bool | str) -> None:  # ruff: ignore[boolean-annotated-positional-parameter]
    """Raise if a validator result is an error message.

    Args:
        result: The value returned by one of the ``validate_*`` functions.

    Raises:
        AsteriskCliError: If ``result`` is not True.
    """
    if result is not True:
        raise AsteriskCliError(str(result))


def normalize_mac_addr(mac_address: str) -> str:
    """Convert a MAC address to the stored form: 12 uppercase characters.

    Removes surrounding whitespace and ``:``, ``-``, and ``.`` separators,
    then uppercases. This only reformats; use ``validate_mac_addr`` to
    check that the result is a real MAC address.

    Args:
        mac_address: The MAC address as typed, e.g. ``aa:bb:cc:dd:ee:ff``.

    Returns:
        The normalized MAC address, e.g. ``AABBCCDDEEFF``.
    """
    return _MAC_SEPARATORS.sub("", mac_address).strip().upper()


def validate_mac_addr(mac_address: str) -> bool | str:
    """Check whether a given MAC address is valid.

    Args:
        mac_address: The MAC address to validate.

    Returns:
        True if the MAC address is valid, otherwise an error message.
    """
    raw_mac: str = normalize_mac_addr(mac_address)
    if len(raw_mac) != MAC_ADDRESS_LENGTH:
        return "MAC address must be 12 digits."

    if not re.fullmatch(r"^[0-9A-F]{12}$", raw_mac):
        return "MAC address must contain hexadecimal characters."

    return True


def validate_email(email: str) -> str | bool:
    """Check whether a given email address is valid.

    Args:
        email: The email to validate.

    Returns:
        True if email is valid, error string otherwise.
    """
    email = email.strip()
    parts: list[str] = email.split("@")

    if len(parts) != _EMAIL_PARTS_COUNT or not parts[0] or not parts[1]:
        return "Malformed email! Must follow local@domain format."

    domain_part = parts[1]
    domain_parts: list[str] = domain_part.split(".")

    if len(domain_part) > _MAX_DOMAIN_LENGTH:
        return "Malformed email! Domain name is too long."

    if len(domain_parts) < _MIN_DOMAIN_LABELS:
        return "Malformed email! Domain name must include a TLD (e.g., .com)."

    for label in domain_parts:
        if not _LABEL_REGEX.match(label):
            return (
                "Malformed email! Subdomains must be 1-63 chars long and "
                "contain only letters, numbers, or internal hyphens."
            )

    tld = domain_parts[-1]
    if not _TLD_REGEX.match(tld):
        return (
            "Malformed email! Top-level domain must be at least 2 letters "
            "(e.g., .com, .org)."
        )

    return True


def validate_vm_password(password: str) -> bool | str:
    """Validate the voicemail password.

    Args:
        password: The new voicemail password to validate.

    Returns:
        True if the password is valid,
            otherwise a string with an error message.
    """
    if len(password) < MINIMUM_VM_PASSWORD_LENGTH or not password.isdigit():
        return (
            "Password must be at least a "
            f"{MINIMUM_VM_PASSWORD_LENGTH}-digit number."
        )
    return True
