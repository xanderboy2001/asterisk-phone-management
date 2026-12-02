"""Provisioning, deprovisioning, and MAC-replacement services for phones."""

import dataclasses
import re
import secrets
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from asterisk_phone_management.core.constants import (
    MAILBOX_CONTEXT,
    SEARCH_BY_EXTENSION,
    SEARCH_BY_MAC,
    SEP_PREFIX,
    XML_CONFIG_EXTENSION,
    log,
)
from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
    AsteriskServiceError,
    FileTransactionError,
)
from asterisk_phone_management.core.files import (
    atomic_write_text,
    copy_file_safe,
)
from asterisk_phone_management.core.settings import Settings, get_settings
from asterisk_phone_management.core.transactions import ConfigTransaction
from asterisk_phone_management.core.validators import (
    ensure_valid,
    normalize_mac_addr,
    validate_caller_id,
    validate_email,
    validate_extension,
    validate_mac_addr,
    validate_vm_field,
)
from asterisk_phone_management.schemas.models import (
    Phone,
    Voicemail,
)
from asterisk_phone_management.services.lookup import (
    get_caller_id_from_ext,
    get_ext_from_mac,
    get_mac_from_ext,
)
from asterisk_phone_management.services.search import (
    extension_line_re,
    search_for_extension,
    search_for_mac_address,
    voicemail_line_re,
)

# Template placeholder for the phone's SIP password. Put it in the line's
# <authPassword> element of SEP0000000.cnf.xml.
# This is a template marker replaced by a generated secret, not a credential.
SECRET_PLACEHOLDER: str = "--SIPSECRET--"  # ruff: ignore[hardcoded-password-string]

# 18 random bytes = 24 URL-safe characters (144 bits). Only letters,
# digits, "-" and "_", so the value is safe in sip.conf and in XML.
_SECRET_BYTES: int = 18

# A sip.conf "secret=" line: the key, the value, then any trailing comment.
_SECRET_LINE_RE = re.compile(
    r"^(?P<key>\s*secret\s*=>?\s*)(?P<value>[^;\r\n]*)(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)

SecretMode = Literal["random", "mac"]


def _sip_secret_for(mac_address: str) -> str:
    """Return the SIP password for a new or replaced phone.

    Args:
        mac_address: The phone's normalized MAC address.

    Returns:
        A random secret, or ``SEP<MAC>`` in legacy ``mac`` mode.

    Raises:
        AsteriskCliError: If the secret mode setting is invalid.
    """
    # "mac" names the legacy secret-generation mode, not a password.
    if get_settings().sip_secret_mode == "mac":  # ruff: ignore[hardcoded-password-string]
        log.warning(
            "Legacy SIP secret mode is on (ASTERISK_CLI_SIP_SECRET_MODE=mac): "
            "the new password is derived from the MAC address and is easy "
            "to guess."
        )
        return f"{SEP_PREFIX}{mac_address}"
    return secrets.token_urlsafe(_SECRET_BYTES)


def _check_template() -> None:
    """Make sure the .cnf.xml template can carry the SIP password.

    Without the placeholder, a new phone's config would hold a different
    password from sip.conf and the phone could not register.

    Raises:
        AsteriskCliError: If the template can't be read or has no
            ``--SIPSECRET--`` placeholder.
    """
    try:
        template = get_settings().xml_template.read_text(encoding="utf-8")
    except OSError as e:
        msg = f"Cannot read phone template {get_settings().xml_template}: {e}"
        log.error(msg)
        raise AsteriskCliError(msg) from e
    if SECRET_PLACEHOLDER not in template:
        msg = (
            f"{get_settings().xml_template.name} has no --SIPSECRET-- "
            "placeholder. Put it in the line's <authPassword> element so "
            "phones get their SIP password."
        )
        log.error(msg)
        raise AsteriskCliError(msg)


def _set_sip_secret(sip_conf: Path, mac_address: str, secret: str) -> None:
    """Replace the ``secret=`` value in one phone's sip.conf section.

    Indentation and any trailing comment on the line are kept. Every other
    line, including other phones' secrets, is left alone.

    Args:
        sip_conf: Path to sip.conf.
        mac_address: MAC address whose ``[SEP<MAC>]`` section to update.
        secret: The new SIP password.

    Raises:
        AsteriskCliError: If the section doesn't have exactly one
            ``secret=`` line.
    """
    lines = sip_conf.read_text(encoding="utf-8").splitlines(keepends=True)
    target_header = f"[{SEP_PREFIX}{mac_address}]".upper()
    in_section = False
    found = 0
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("["):
            in_section = stripped.upper().startswith(target_header)
            continue
        match = _SECRET_LINE_RE.match(line) if in_section else None
        if match is None:
            continue
        found += 1
        lines[index] = f"{match['key']}{secret}{match['rest']}"
    if found != 1:
        msg = (
            f"Expected one secret= line in the {target_header} section of "
            f"{sip_conf.name}, found {found}."
        )
        log.error(msg)
        raise AsteriskCliError(msg)
    atomic_write_text(sip_conf, "".join(lines))
    # The secret itself is never logged.
    log.debug("Set a new SIP secret for %s", target_header)


def _patch_cnf_xml(file_path: Path, placeholder: str, new_value: str) -> None:
    """Replace placeholder text in a .cnf.xml configuration file.

    Args:
        file_path: Path to the .cnf.xml file.
        placeholder: Text template string to replace.
        new_value: Value to insert into the file.
    """
    content: str = file_path.read_text(encoding="utf-8")
    updated_content: str = content.replace(placeholder, new_value)
    atomic_write_text(file_path, updated_content)


def _remove_cnf_xml(file_path: Path) -> None:
    """Delete a specified .cnf.xml configuration file.

    Args:
        file_path: Target path of the file to unlink.

    Raises:
        AsteriskCliError: If the file's extension is not .cnf.xml.
        FileTransactionError: If deletion fails due to permissions or
            another OS-level error.
    """
    if file_path.suffixes != [".cnf", ".xml"]:
        msg = "Provided file is not a .cnf.xml file!"
        log.error(msg)
        raise AsteriskCliError(msg)

    try:
        file_path.unlink()
        log.debug("Deleted %s!", file_path)
    except PermissionError as e:
        msg = f"Invalid permissions to delete {file_path}"
        log.error(msg)
        raise FileTransactionError(msg) from e
    except OSError as e:
        msg = f"OS error when deleting {file_path}"
        log.error(msg)
        raise FileTransactionError(msg) from e


def _remove_sip_section(sip_conf: Path, mac_address: str) -> None:
    """Remove a SIP device section from sip.conf based on MAC address.

    Args:
        sip_conf: Path to sip.conf.
        mac_address: MAC address of device section to purge.
    """
    content = sip_conf.read_text(encoding="utf-8")
    lines: list[str] = content.splitlines()
    new_lines: list[str] = []
    skip: bool = False

    target_header: str = f"[{SEP_PREFIX}{mac_address}]".upper()

    for line in lines:
        stripped: str = line.strip()
        if stripped.startswith("["):
            skip = stripped.upper().startswith(target_header)

        if not skip:
            new_lines.append(line)

    atomic_write_text(sip_conf, "\n".join(new_lines) + "\n")
    log.debug("Removed section %s from %s", target_header, sip_conf.name)


def _remove_extension_lines(ext_conf: Path, extension: str) -> None:
    """Remove dialplan extension entries from extensions.conf.

    Args:
        ext_conf: Path to extensions.conf.
        extension: Target extension number to remove.
    """
    content = ext_conf.read_text(encoding="utf-8")
    pattern = extension_line_re(extension)
    new_lines = [
        line for line in content.splitlines() if not pattern.search(line)
    ]
    atomic_write_text(ext_conf, "\n".join(new_lines) + "\n")
    log.debug("Removed extension %s entries from %s", extension, ext_conf.name)


def _remove_voicemail_entry(vm_conf: Path, extension: str) -> None:
    """Remove a voicemail box entry from voicemail.conf.

    Args:
        vm_conf: Path to voicemail.conf.
        extension: Extension box number to purge.
    """
    content = vm_conf.read_text(encoding="utf-8")
    pattern = voicemail_line_re(extension)
    new_lines = [
        line for line in content.splitlines() if not pattern.search(line)
    ]
    atomic_write_text(vm_conf, "\n".join(new_lines) + "\n")
    log.debug("Removed voicemail box %s from %s", extension, vm_conf.name)


def remove_phone(phone: Phone) -> None:
    """Deprovision a phone across all system config files and delete XML.

    This function never prompts. Callers confirm with the operator first,
    usually after lookup the phone up with ``resolve_phone``.

    Args:
        phone: The phone to remove.

    Raises:
        AsteriskCliError: If the extension or MAC address is invalid.
            Nothing is changed.
        AsteriskServiceError: If any part of deprovisioning fails. The
            three config files are rolled back to their prior state
            before this is raised.
    """
    # The MAC becomes part of a file name, so check it before using it.
    ensure_valid(result=validate_extension(extension=phone.extension))
    ensure_valid(result=validate_mac_addr(mac_address=phone.mac_address))
    phone = dataclasses.replace(
        phone, mac_address=normalize_mac_addr(mac_address=phone.mac_address)
    )
    xml_path = (
        get_settings().tftpboot
        / f"{SEP_PREFIX}{phone.mac_address}{XML_CONFIG_EXTENSION}"
    )

    try:
        with ConfigTransaction(
            (
                get_settings().sip_conf,
                get_settings().extensions_conf,
                get_settings().voicemail_conf,
            )
        ):
            _remove_sip_section(get_settings().sip_conf, phone.mac_address)
            _remove_extension_lines(
                get_settings().extensions_conf, phone.extension
            )
            _remove_voicemail_entry(
                get_settings().voicemail_conf, phone.extension
            )
            _remove_cnf_xml(xml_path)
    except (OSError, AsteriskCliError) as err:
        msg = f"File system error during phone deprovisioning: {err}"
        raise AsteriskServiceError(msg) from err

    log.info(
        "Successfully deprovisioned phone (Extension: %s, MAC: %s)",
        phone.extension,
        phone.mac_address,
    )


def _cleanup_created_files(created_files: Iterable[Path]) -> None:
    """Remove files created during a failed provisioning attempt.

    Args:
        created_files: Paths of files to delete if they exist.
    """
    for file_path in created_files:
        if file_path.exists():
            try:
                file_path.unlink()
                log.info("Removed orphaned file: %s", file_path)
            except OSError as e:
                log.error(
                    "Failed to remove orphaned file '%s': %s", file_path, e
                )


def _write_provisioning_files(
    phone: Phone,
    voicemail: Voicemail | None,
    created_files: list[Path],
) -> None:
    """Write provisioning entries to sip.conf, extensions.conf, voicemail.conf.

    Args:
        phone: Target Phone dataclass.
        voicemail: Optional Voicemail configuration.
        created_files: Tracking list for generated files, appended to as
            new files are created.
    """
    cnf_path = get_settings().tftpboot / (
        f"{SEP_PREFIX}{phone.mac_address}{XML_CONFIG_EXTENSION}"
    )
    secret = _sip_secret_for(phone.mac_address)
    # Recorded before creating the file, so a partly written file is
    # removed too.
    created_files.append(cnf_path)
    _generate_cnf_xml(
        extension=phone.extension,
        mac_address=phone.mac_address,
        secret=secret,
    )

    sip_content: str = (
        f"\n[{SEP_PREFIX}{phone.mac_address}](phone)\n"
        f"authname={SEP_PREFIX}{phone.mac_address}\n"
        f"secret={secret}\n"
        f"callerid={phone.caller_id}\n"
    )

    if voicemail:
        sip_content += f"mailbox={phone.extension}@{MAILBOX_CONTEXT}\n"

    sip_content += "\n"

    _patch_file(get_settings().sip_conf, sip_content)

    _patch_file(
        get_settings().extensions_conf,
        f"exten => {phone.extension}"
        f",1,Dial(SIP/{SEP_PREFIX}{phone.mac_address},14,t)\n",
    )

    if voicemail:
        _patch_file(
            get_settings().extensions_conf,
            f"exten => {phone.extension},n,Voicemail({phone.extension},u)\n",
        )
        _patch_file(
            get_settings().voicemail_conf,
            f"{phone.extension} = {phone.extension}, {voicemail.name}, "
            f"{voicemail.email},,attach=yes|delete=1\n",
        )


def _provision_phone(
    phone: Phone,
    voicemail: Voicemail | None,
) -> None:
    """Provision phone configuration files and catch IO exceptions.

    Args:
        phone: Phone dataclass.
        voicemail: Optional Voicemail dataclass.

    Raises:
        AsteriskServiceError: If any part of provisioning fails. The
            three config files are rolled back to their prior state,
            and any newly created .cnf.xml file is removed, before this
            is raised.
    """
    created_files: list[Path] = []

    try:
        with ConfigTransaction(
            (
                get_settings().sip_conf,
                get_settings().extensions_conf,
                get_settings().voicemail_conf,
            )
        ):
            _write_provisioning_files(phone, voicemail, created_files)
    except (OSError, AsteriskCliError) as err:
        _cleanup_created_files(created_files)
        msg = f"File system error during registration: {err}"
        raise AsteriskServiceError(msg) from err


def _replace_mac_in_file(file_path: Path, old_mac: str, new_mac: str) -> None:
    """Replace all occurrences of a MAC address in a specified config file.

    Args:
        file_path: Path pointing to the file to update.
        old_mac: The original MAC address string to search for.
        new_mac: The new MAC address string to substitute.
    """
    content = file_path.read_text(encoding="utf-8")

    pattern = re.compile(re.escape(old_mac), re.IGNORECASE)
    updated_content = pattern.sub(repl=new_mac, string=content)

    if updated_content == content:
        log.warning(
            "No occurrences of %s found in %s", old_mac, file_path.name
        )
        return

    atomic_write_text(file_path, updated_content)
    log.info("Updated %s", file_path.name)


def _generate_cnf_xml(extension: str, mac_address: str, secret: str) -> None:
    """Create a new .cnf.xml file from the template with values patched in.

    Args:
        extension: The extension of the new phone.
        mac_address: The MAC address of the new phone.
        secret: The phone's SIP password, written in place of
            ``--SIPSECRET--``.

    Raises:
        AsteriskCliError: If the template can't be read or copied, or
            (in random mode) has no ``--SIPSECRET--`` placeholder.
    """
    # "random" names the secret-generation mode, not a password.
    if get_settings().sip_secret_mode == "random":  # ruff: ignore[hardcoded-password-string]
        _check_template()
    new_cnf_xml: Path = get_settings().tftpboot / (
        f"{SEP_PREFIX}{mac_address}{XML_CONFIG_EXTENSION}"
    )

    copy_file_safe(src=get_settings().xml_template, dst=new_cnf_xml)

    _patch_cnf_xml(
        file_path=new_cnf_xml,
        placeholder="--EXTENNUMBER--",
        new_value=extension,
    )
    log.debug(
        "Patched extension '%s' into new .cnf.xml file '%s'.",
        extension,
        new_cnf_xml,
    )

    _patch_cnf_xml(
        file_path=new_cnf_xml,
        placeholder="--SEPMAC--",
        new_value=f"{SEP_PREFIX}{mac_address}",
    )
    log.debug(
        "Patched MAC address '%s' into new .cnf.xml file '%s'.",
        mac_address,
        new_cnf_xml,
    )

    _patch_cnf_xml(
        file_path=new_cnf_xml,
        placeholder=SECRET_PLACEHOLDER,
        new_value=secret,
    )
    # The secret itself is never logged.
    log.debug("Patched SIP secret into new .cnf.xml file '%s'.", new_cnf_xml)

    log.info("Successfully created and patched '%s'", new_cnf_xml)


def _patch_file(file_path: Path, content: str) -> None:
    """Append a given string to a config file.

    The whole file is rewritten atomically, so readers never see a
    partly appended entry.

    Args:
        file_path: Path of file to modify.
        content: String content to append.
    """
    existing = file_path.read_text(encoding="utf-8")
    atomic_write_text(file_path, existing + content)
    # Content is deliberately not logged: it can contain SIP secrets and
    # voicemail details.
    log.debug("Appended %d characters to '%s'", len(content), file_path)


def _validate_registration(phone: Phone, voicemail: Voicemail | None) -> None:
    """Validate every field that will be written to the config files.

    Args:
        phone: The phone being registered.
        voicemail: Optional voicemail configuration for the phone.

    Raises:
        AsteriskCliError: If any field is invalid.
    """
    ensure_valid(validate_extension(phone.extension))
    ensure_valid(validate_mac_addr(phone.mac_address))
    # An empty caller ID is allowed: the phone is registered without one

    if phone.caller_id:
        ensure_valid(validate_caller_id(phone.caller_id))
    if voicemail is not None:
        ensure_valid(validate_vm_field(voicemail.name))
        ensure_valid(validate_vm_field(voicemail.email))
        ensure_valid(validate_email(voicemail.email))


def resolve_phone(search_method: str, search_key: str) -> Phone:
    """Find an existing phone by extension or MAC address.

    This function only reads configuration. It never prompts, displays
    a table, or changes files.

    Args:
        search_method: Either SEARCH_BY_EXTENSION or SEARCH_BY_MAC.
        search_key: The extension or MAC address to look up.

    Returns:
        The resolved extension, normalized MAC address, and caller ID.

    Raises:
        AsteriskCliError: If the search method or key is invalid, no
            phone is found, or the phone's identity cannot be resolved.
    """
    if search_method == SEARCH_BY_EXTENSION:
        ensure_valid(validate_extension(search_key))
        extension = search_key
        extension_matches = search_for_extension(extension)

        if not extension_matches:
            msg = f"Could not find phone with extension {extension}."
            raise AsteriskCliError(msg)

        mac_address = get_mac_from_ext(matches=extension_matches)

    elif search_method == SEARCH_BY_MAC:
        ensure_valid(validate_mac_addr(search_key))
        mac_address = normalize_mac_addr(search_key)
        mac_matches = search_for_mac_address(mac_address)

        if not mac_matches:
            msg = f"Could not find phone with MAC address '{mac_address}'."
            raise AsteriskCliError(msg)

        extension = get_ext_from_mac(matches=mac_matches)
        ensure_valid(validate_extension(extension))
        extension_matches = search_for_extension(extension)

        if not extension_matches:
            msg = (
                f"Found MAC address '{mac_address}', but no configuration "
                f"for its extension {extension}."
            )
            raise AsteriskCliError(msg)

    else:
        msg = f"Invalid search method: {search_method!r}."
        raise AsteriskCliError(msg)

    # Validate values read from configuration as well as caller input.
    ensure_valid(validate_mac_addr(mac_address))
    mac_address = normalize_mac_addr(mac_address)
    caller_id = get_caller_id_from_ext(matches=extension_matches)

    return Phone(
        extension=extension,
        mac_address=mac_address,
        caller_id=caller_id,
    )


def register_phone(phone: Phone, voicemail: Voicemail | None = None) -> None:
    """Register a new phone in every config file and create its own XML.

    This function never prompts. Callers confirm with the operator first.

    Args:
        phone: The extension, MAC address, and caller ID to register.
        voicemail: Optional voicemail configuration for the phone.

    Raises:
        AsteriskCliError: If any phone or voicemail field is invalid.
        AsteriskServiceError: If the extension or MAC address is already
            in use, or if provisioning fails. On failure, the config
            files are rolled back and any new ``.cnf.xml`` is removed.
    """
    _validate_registration(phone, voicemail)
    # Store the MAC in one form so later searches and edits find it.
    phone: Phone = dataclasses.replace(
        phone, mac_address=normalize_mac_addr(phone.mac_address)
    )
    if search_for_extension(phone.extension):
        msg = f"Extension {phone.extension} is already in use."
        raise AsteriskServiceError(msg)

    if search_for_mac_address(phone.mac_address):
        msg = f"MAC address {phone.mac_address} is already in use."
        raise AsteriskServiceError(msg)
    _provision_phone(phone, voicemail)


def _swap_phone_mac(
    extension: str, old_mac: str, new_mac: str, created_files: list[Path]
) -> None:
    """Swap a phone's MAC address while preserving its extension.

    Args:
        extension: Extension assigned to the phone being replaced.
        old_mac: Normalized MAC address of the current phone.
        new_mac: Normalized MAC address of the replacement phone.
        created_files: Paths created during replacement for failure cleanup.

    Raises:
        AsteriskCliError: If the phone identity changed, the new MAC is already
            registered, its configuration file exists, or a required helper
            cannot complete the swap.
    """
    settings: Settings = get_settings()
    # The caller may have looked the phone up some time ago.
    # Recheck its identity while holding the lock.
    current_phone: Phone = resolve_phone(
        search_method=SEARCH_BY_EXTENSION, search_key=extension
    )
    if current_phone.mac_address != old_mac:
        msg = (
            f"Extension {extension} no longer belongs to "
            f"MAC {old_mac}. Search again."
        )
        raise AsteriskCliError(msg)

    if search_for_mac_address(mac_address=new_mac):
        msg = "Phone with the provided MAC address already exists."
        raise AsteriskCliError(msg)

    new_cnf_file: Path = settings.tftpboot / (
        f"{SEP_PREFIX}{new_mac}{XML_CONFIG_EXTENSION}"
    )
    # Do not overwrite an existing file or delete it during
    # cleanup if it was not created by this operation.
    if new_cnf_file.exists():
        msg = (
            f"Replacement configuration {new_cnf_file.name} "
            "already exists. Resolve it before replacing the phone."
        )
        raise AsteriskCliError(msg)

    secret: str = _sip_secret_for(mac_address=new_mac)

    # Record the path before generation so a partial new file
    # is cleaned up if generation fails
    created_files.append(new_cnf_file)
    _generate_cnf_xml(extension=extension, mac_address=new_mac, secret=secret)

    for config_file in (settings.sip_conf, settings.extensions_conf):
        _replace_mac_in_file(
            file_path=config_file, old_mac=old_mac, new_mac=new_mac
        )

    _set_sip_secret(
        sip_conf=settings.sip_conf, mac_address=new_mac, secret=secret
    )


def replace_phone(phone: Phone, new_mac_address: str) -> None:
    """Move an extension to a new phone by swapping its MAC address.

    This function never prompts. Callers look the phone up with
    ``resolve_phone`` and confirm with the operator first. The phone's
    identity is checked again under the config lock, so a change made
    while the operator was deciding is caught.

    Nothing is changed until the new MAC address has been entered and
    checked. The new phone's ``.cnf.xml`` is created and both config files
    are updated before the old phone's ``.cnf.xml`` is deleted, so a
    failure at any point leaves the old phone working.

    The phone gets a new SIP secret: random by default, or ``SEP<MAC>`` in
    legacy ``mac`` mode.

    Args:
        phone: The phone being replaced, as returned by ``resolve_phone``.
        new_mac_address: The replacement phone's MAC address, in any
            accepted format.

    Raises:
        AsteriskCliError: If the extension or either MAC address is
            invalid, or the new MAC address is the same as the current
            one. Nothing is changed.
        AsteriskServiceError: If the extension no longer belongs to the
            old MAC, the new MAC address is already registered, or
            creating the new ``.cnf.xml`` or updating the config files
            fails. On failure, sip.conf and extensions.conf are rolled
            back, any new ``.cnf.xml`` is removed, and the old
            ``.cnf.xml`` is left in place.
    """
    ensure_valid(validate_extension(phone.extension))
    ensure_valid(validate_mac_addr(phone.mac_address))
    ensure_valid(validate_mac_addr(new_mac_address))

    old_mac_address = normalize_mac_addr(phone.mac_address)
    new_mac_address = normalize_mac_addr(new_mac_address)

    if new_mac_address == old_mac_address:
        msg = "New MAC address matches the current one. Nothing to replace."
        raise AsteriskCliError(msg)

    settings = get_settings()
    old_cnf_file = settings.tftpboot / (
        f"{SEP_PREFIX}{old_mac_address}{XML_CONFIG_EXTENSION}"
    )

    created_files: list[Path] = []

    try:
        with ConfigTransaction((settings.sip_conf, settings.extensions_conf)):
            _swap_phone_mac(
                extension=phone.extension,
                old_mac=old_mac_address,
                new_mac=new_mac_address,
                created_files=created_files,
            )
    except (OSError, AsteriskCliError) as err:
        _cleanup_created_files(created_files)
        msg = f"Phone replace failed: {err}"
        log.error(msg)
        raise AsteriskServiceError(msg) from err

    log.info(
        "Updated sip.conf and extensions.conf with the new MAC address "
        "and a new SIP secret."
    )

    # Configuration changes have committed. Failure to remove the old
    # XML is reported as a warning, not as a failed replacement.
    try:
        _remove_cnf_xml(old_cnf_file)
    except FileTransactionError as err:
        log.warning(
            "Replacement succeeded, but the previous phone configuration "
            "file %s could not be deleted (%s). Remove it manually "
            "if it still exists.",
            old_cnf_file,
            err,
        )

    log.info("Phone replacement completed successfully.")
