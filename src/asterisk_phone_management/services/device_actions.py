"""Services for device interactions, reloading modules, and SSH actions."""

import contextlib
import re
import shutil

# Device actions intentionally invoke trusted local system utilities.
import subprocess  # ruff: ignore[suspicious-subprocess-import]
from dataclasses import dataclass

import pexpect

from asterisk_phone_management.core.constants import (
    SEP_PREFIX,
    log,
)
from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
    AsteriskServiceError,
    DeviceCommunicationError,
    RebootUnconfirmedError,
)
from asterisk_phone_management.core.settings import get_settings
from asterisk_phone_management.core.validators import (
    ensure_valid,
    validate_extension,
)
from asterisk_phone_management.schemas.models import ActiveCall
from asterisk_phone_management.services.lookup import get_mac_from_ext
from asterisk_phone_management.services.search import (
    ConfigMatch,
    search_for_extension,
)

EXPECTED_FIELD_COUNT: int = len(ActiveCall.FIELD_ORDER)

# Seconds to wait for a phone to close the SSH session after ``reboot``.
# Kept equal to the default prompt timeout unless real phones have been
# timed. Raise it if phones often take longer to drop the session.
_DISCONNECT_TIMEOUT: int = 5


@dataclass(frozen=True)
class AsteriskModule:
    """An Asterisk module that can be reloaded from the Asterisk CLI.

    Attributes:
        command: The CLI command that reloads it, e.g. ``sip reload``.
        name: A human-readable name for log and UI messages.
    """

    command: str
    name: str


VOICEMAIL_MODULE = AsteriskModule(
    "voicemail reload", "voicemail configuration"
)
SIP_MODULE = AsteriskModule("sip reload", "SIP configuration")
DIALPLAN_MODULE = AsteriskModule("dialplan reload", "dialplan")


def _asterisk_binary() -> str:
    """Return the full path of the ``asterisk`` command.

    Returns:
        The absolute path to the ``asterisk`` executable.

    Raises:
        AsteriskCliError: If ``asterisk`` isn't installed or isn't on PATH.
    """
    asterisk_path: str | None = shutil.which("asterisk")
    if asterisk_path is None:
        msg = "The 'asterisk' command was not found on the system."
        log.error(msg)
        raise AsteriskCliError(msg)
    return asterisk_path


def _get_ip_address(mac_address: str) -> str:
    """Get the IP address of a phone based on its MAC address.

    Args:
        mac_address: The MAC address of the phone.

    Returns:
        The IP address of the phone if found.

    Raises:
        AsteriskCliError: If the ``asterisk`` command isn't installed.
        DeviceCommunicationError: If the peer's IP address cannot be
            retrieved from Asterisk.
    """
    sep_mac: str = f"{SEP_PREFIX}{mac_address}"
    asterisk_path = _asterisk_binary()
    try:
        # Asterisk is resolved 1st and receives argv directly without a shell
        output = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
            [asterisk_path, "-rx", f"sip show peer {sep_mac}"],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as e:
        msg = "Failed to get IP address of phone."
        log.error(msg)
        raise DeviceCommunicationError(msg) from e

    match: re.Match[str] | None = re.search(
        pattern=r"(?:Addr->IP|Address-IP)\s*:\s*([0-9]{1,3}(?:\.[0-9]{1,3}){3})",
        string=output.stdout,
    )
    ip_address: str = str(match.group(1)) if match is not None else ""

    # Asterisk reports 0.0.0.0 for a peer that isn't registered.
    # Asterisk uses 0.0.0.0 as unregistered-peer sentinel, not a bind address.
    if not ip_address or ip_address == "0.0.0.0":  # ruff: ignore[hardcoded-bind-all-interfaces]
        msg = f"Could not resolve an IP address for {sep_mac}."
        log.error(msg)
        raise DeviceCommunicationError(msg)
    return ip_address


def _get_phone_credentials() -> tuple[str, str]:
    """Return the configured phone SSH username and password.

    Returns:
        The username and password, in that order.

    Raises:
        AsteriskCliError: If either value is unset or empty.
    """
    user = get_settings().phone_ssh_user
    password = get_settings().phone_ssh_pass.get_secret_value()
    missing: list[str] = []
    if not user.strip():
        missing.append("ASTERISK_CLI_PHONE_SSH_USER")
    if not password.strip():
        missing.append("ASTERISK_CLI_PHONE_SSH_PASS")
    if missing:
        msg = (
            "Phone SSH credentials are not configured. Set "
            f"{' and '.join(missing)}."
        )
        log.error(msg)
        raise AsteriskCliError(msg)
    return user, password


def _ssh_args(username: str, ip_address: str, timeout: int) -> list[str]:
    """Build the ``ssh`` arguments used to reach a phone.

    Args:
        username: The phone's SSH username.
        ip_address: The phone's IP address.
        timeout: Seconds to wait for the TCP connection.

    Returns:
        Arguments for ``ssh``, with every option before the destination.
    """
    return [
        "-t",
        # Trust a phone's key on 1st connect; refuse if it later changes.
        "-o",
        "StrictHostKeyChecking=accept-new",
        # Fail fast when a phone is unreachable.
        "-o",
        f"ConnectTimeout={timeout}",
        # A wrong password ends the session instead of re-prompting.
        "-o",
        "NumberOfPasswordPrompts=1",
        # Nothing after this can be read as an ssh option.
        "--",
        f"{username}@{ip_address}",
    ]


def _send_reboot_command(
    child: "pexpect.spawn[str]", password: str, disconnect_timeout: int
) -> bool:
    """Send SSH debug authentication and reboot commands to a Cisco IP phone.

    After ``reboot`` is sent, wait for the phone to close the session.
    A phone that restarts drops the connection, so only that counts as
    confirmation.

    Args:
        child: Spawned pexpect process connected to the phone.
        password: Password for phone SSH access.
        disconnect_timeout: Seconds to wait for the session to close after
            ``reboot`` is sent.

    Returns:
        True if the phone closed the session after ``reboot``. False if
        the session was still open after ``disconnect_timeout`` seconds.

    Raises:
        pexpect.TIMEOUT: If a prompt before ``reboot`` doesn't appear in time.
        pexpect.EOF: If the session ends before ``reboot`` is sent.
    """
    # Prompt/response pairs for the Cisco debug login, in order.
    dialogue: tuple[tuple[str, str], ...] = (
        ("password:", password),
        ("login:", "debug"),
        ("Password:", "debug"),
        ("DEBUG>", "reboot"),
    )
    for prompt, response in dialogue:
        log.debug("Waiting for %r", prompt)
        child.expect(prompt)
        child.sendline(response)
    # Listing TIMEOUT as a pattern returns its index instead of raising,
    # so a quiet session can be reported as unconfirmed.
    matched = child.expect(
        [pexpect.EOF, pexpect.TIMEOUT], timeout=disconnect_timeout
    )
    return matched == 0


def _close_quietly(child: "pexpect.spawn[str]") -> None:
    """Terminate an ssh session, ignoring errors during shutdown.

    Args:
        child: The spawned ssh process to close.
    """
    with contextlib.suppress(pexpect.ExceptionPexpect, OSError):
        child.close(force=True)


def _invoke_phone_reboot(
    ip_address: str, username: str, password: str, timeout: int = 5
) -> bool:
    """Reboot a Cisco IP phone by automating system SSH via pexpect.

    Connects with the system's ``ssh`` binary, completes the two-stage Cisco
    debug login, and sends ``reboot``. The ssh process is always closed
    before returning or raising.

    Args:
        ip_address: The target phone's IP address.
        username: The initial SSH username (e.g., 'admin')
        password: The initial SSH password.
        timeout: Maximum time in seconds to wait for each prompt.
            Defaults to 5.

    Returns:
        True if ``reboot`` was sent and the session then closed the session.
        False if ssh couldn't start, or the session ended or timed out before
        ``reboot`` was sent (unreachable, wrong password, or an unexpected
        prompt).

    Raises:
        RebootUnconfirmedError: If ``reboot`` was sent but the session was
            still open after ``_DISCONNECT_TIMEOUT`` seconds. The phone may
            not have restarted.
    """
    log.info("Connecting to %s via SSH...", ip_address)
    try:
        child: pexpect.spawn[str] = pexpect.spawn(
            command="ssh",
            args=_ssh_args(username, ip_address, timeout),
            encoding="utf-8",
            timeout=timeout,
        )
    except (pexpect.ExceptionPexpect, OSError) as e:
        log.error("Could not start an SSH session to %s: %s", ip_address, e)
        return False
    try:
        disconnected = _send_reboot_command(
            child, password, _DISCONNECT_TIMEOUT
        )
    except (pexpect.TIMEOUT, pexpect.EOF) as e:
        log.error(
            "SSH session with %s ended before the reboot command was sent "
            "(%s).",
            ip_address,
            type(e).__name__,
        )
        log.debug("pexpect details: %s", e)
        return False
    except (pexpect.ExceptionPexpect, OSError) as e:
        log.error("SSH session with %s failed: %s", ip_address, e)
        return False
    finally:
        _close_quietly(child)

    if not disconnected:
        msg = (
            f"Sent reboot to {ip_address}, but the phone didn't disconnect "
            f"within {_DISCONNECT_TIMEOUT}s. Check whether it restarted."
        )
        log.warning(msg)
        raise RebootUnconfirmedError(msg)

    log.info("Phone %s closed the session after reboot", ip_address)
    return True


def _is_asterisk_running() -> bool:
    """Check if the Asterisk process is currently running under pgrep.

    Returns:
        True if the Asterisk process is running, False otherwise.

    Raises:
        AsteriskCliError: If the 'pgrep' command was not found or could
            not be executed.
    """
    pgrep_path: str | None = shutil.which("pgrep")
    if pgrep_path is None:
        msg = "The 'pgrep' command was not found on the system."
        log.error(msg)
        raise AsteriskCliError(msg)

    try:
        # pgrep is resolved 1st and receives fixed arguments without a shell
        result = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
            [pgrep_path, "-x", "asterisk"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError as e:
        msg = f"Failed to execute pgrep: {e}"
        log.error(msg)
        raise AsteriskCliError(msg) from e

    return result.returncode == 0


def reload_asterisk_module(command: str, friendly_name: str) -> None:
    """Reload a specific Asterisk module using the Asterisk CLI.

    Args:
        command: The CLI command to execute (e.g., 'sip reload').
        friendly_name: Human-readable name of the module for log messages.

    Raises:
        AsteriskCliError: If the 'asterisk' executable is missing.
        AsteriskServiceError: If the reload command fails.
    """
    asterisk_path = _asterisk_binary()

    log.info("Reloading %s...", friendly_name)
    try:
        # Asterisk is resolved 1st and receives argv directly without a shell
        subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
            [asterisk_path, "-rx", command],
            check=True,
            capture_output=True,
            text=True,
        )
        log.info("%s reloaded successfully.", friendly_name.capitalize())
    except subprocess.CalledProcessError as e:
        msg = f"Failed to reload {friendly_name}: {e.stderr.strip()}"
        log.error(msg)
        raise AsteriskServiceError(msg) from e


def reload_asterisk() -> None:
    """Execute the reload workflow for all configured Asterisk modules.

    Raises:
        AsteriskCliError: If ``pgrep`` or ``asterisk`` is unavailable or
            cannot be executed.
        AsteriskServiceError: If Asterisk is not running, or if any
            module fails to reload.
    """
    if not _is_asterisk_running():
        msg = "Asterisk is not running. Please start Asterisk and try again."
        log.error(msg)
        raise AsteriskServiceError(msg)

    for module in (VOICEMAIL_MODULE, SIP_MODULE, DIALPLAN_MODULE):
        reload_asterisk_module(
            command=module.command, friendly_name=module.name
        )

    log.info("All configurations reloaded successfully.")


def get_active_calls() -> list[ActiveCall]:
    """Fetch active calls from Asterisk and parse them into dataclasses.

    Returns:
        List of ActiveCall objects representing current calls. Returns
        an empty list if Asterisk cannot be reached or reports no calls.
    """
    try:
        # Asterisk is resolved 1st and receives fixed arguments without a shell
        result = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true]
            [_asterisk_binary(), "-rx", "core show channels concise"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, OSError, AsteriskCliError):
        # The dashboard keeps polling; it shows "no calls" until Asterisk
        # is reachable again.
        return []

    calls: list[ActiveCall] = []
    parse_errors: int = 0

    for line in result.stdout.strip().split("\n"):
        if not line:
            continue

        parts = line.split("!")

        if len(parts) < EXPECTED_FIELD_COUNT:
            parse_errors += 1
            msg = (
                "Skipping malformed line "
                f"(expected {EXPECTED_FIELD_COUNT} fields, got {len(parts)}): "
                f"{line[:50]}"
            )
            log.debug(msg)
            continue

        fields = dict(zip(ActiveCall.FIELD_ORDER, parts, strict=False))
        calls.append(ActiveCall(**fields))

    if parse_errors:
        msg = (
            f"Skipped {parse_errors} malformed line(s) while "
            "parsing active calls."
        )
        log.warning(msg)

    return calls


def reboot_phone(extension: str) -> None:
    """Reboot a phone given its extension.

    The reboot only counts as successful if the phone closes the SSH
    session after ``reboot`` is sent.

    Args:
        extension: The target phone extension.

    Raises:
        AsteriskCliError: If the extension is invalid, the phone SSH
            credentials are not configured, or no MAC address can be
            found for the extension.
        DeviceCommunicationError: If the phone's IP address cannot be
            resolved, or the reboot command could not be delivered.
        RebootUnconfirmedError: A ``DeviceCommunicationError`` raised if
            ``reboot`` was sent but the phone didn't disconnect, so the
            restart is unconfirmed.
    """
    ensure_valid(validate_extension(extension))
    username, password = _get_phone_credentials()
    extension_matches: list[ConfigMatch] = search_for_extension(extension)
    mac_address: str = get_mac_from_ext(extension_matches)
    ip_address: str = _get_ip_address(mac_address)

    success = _invoke_phone_reboot(
        ip_address=ip_address,
        username=username,
        password=password,
    )

    if not success:
        msg = f"Failed to deliver reboot command to {ip_address}."
        raise DeviceCommunicationError(msg)
