"""Unit tests for device actions, SSH commands, and Asterisk interactions."""

import subprocess
from collections.abc import Callable
from unittest.mock import MagicMock, call

import pexpect
import pytest
from pytest_mock import MockerFixture

from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
    AsteriskServiceError,
    DeviceCommunicationError,
    RebootUnconfirmedError,
)
from asterisk_phone_management.core.settings import get_settings
from asterisk_phone_management.services import device_actions
from asterisk_phone_management.services.device_actions import reboot_phone


@pytest.fixture
def phone_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provide fake phone SSH credentials for reboot tests."""
    monkeypatch.setenv("ASTERISK_CLI_PHONE_SSH_USER", "test-user")
    monkeypatch.setenv("ASTERISK_CLI_PHONE_SSH_PASS", "test-pass")
    get_settings.cache_clear()


@pytest.fixture
def mock_run(patch_module: Callable[..., None]) -> MagicMock:
    """Replace ``subprocess.run`` as seen by device_actions only.

    Returns:
        The mock that stands in for ``subprocess.run``.
    """
    run = MagicMock()
    patch_module(device_actions, "subprocess", run=run)
    return run


@pytest.fixture
def mock_spawn(patch_module: Callable[..., None]) -> MagicMock:
    """Replace ``pexpect.spawn`` as seen by device_actions only.

    Returns:
        The mock that stands in for ``pexpect.spawn``.
    """
    spawn = MagicMock()
    patch_module(device_actions, "pexpect", spawn=spawn)
    return spawn


def _which(patch_module: Callable[..., None], path: str | None) -> None:
    """Make ``shutil.which`` return one path, for device_actions only.

    Args:
        patch_module: The ``patch_module`` fixture.
        path: What every lookup returns; None means "not installed".
    """
    patch_module(device_actions, "shutil", which=MagicMock(return_value=path))


@pytest.fixture
def asterisk_installed(mocker: MockerFixture) -> None:
    """Pretend the ``asterisk`` command is installed."""
    mocker.patch.object(
        device_actions, "_asterisk_binary", return_value="/usr/sbin/asterisk"
    )


@pytest.mark.usefixtures("asterisk_installed")
def test_get_ip_address_success(mock_run: MagicMock) -> None:
    """Verify get ip address success."""
    mock_run.return_value.stdout = "Addr->IP : 192.168.1.50:5060\n"

    ip = device_actions._get_ip_address("112233445566")
    assert ip == "192.168.1.50"


@pytest.mark.usefixtures("asterisk_installed")
def test_get_ip_address_invalid_or_zero(mock_run: MagicMock) -> None:
    """Verify get ip address invalid or zero."""
    mock_run.return_value.stdout = "Addr->IP : 0.0.0.0:5060\n"

    with pytest.raises(
        DeviceCommunicationError, match="Could not resolve an IP address"
    ):
        device_actions._get_ip_address("112233445566")


@pytest.mark.usefixtures("asterisk_installed")
def test_get_ip_address_subprocess_failure(mock_run: MagicMock) -> None:
    """Verify get ip address subprocess failure."""
    mock_run.side_effect = subprocess.CalledProcessError(1, "cmd")

    with pytest.raises(
        DeviceCommunicationError, match="Failed to get IP address"
    ):
        device_actions._get_ip_address("112233445566")


@pytest.mark.usefixtures("asterisk_installed")
def test_get_ip_address_no_regex_match(mock_run: MagicMock) -> None:
    """Verify get ip address no regex match."""
    mock_run.return_value.stdout = "Description: SIP Peer\nStatus: OK\n"

    with pytest.raises(
        DeviceCommunicationError, match="Could not resolve an IP address"
    ):
        device_actions._get_ip_address("112233445566")


PROMPTS = ("password:", "login:", "Password:", "DEBUG>")


def _child(expect_results: list[object]) -> MagicMock:
    """Build a fake ssh session whose ``expect`` calls return in order.

    Args:
        expect_results: Return values (or exceptions to raise) for each
            successive ``expect`` call.

    Returns:
        The fake spawned process.
    """
    child = MagicMock()
    child.expect.side_effect = expect_results
    return child


def test_send_reboot_command_follows_dialogue() -> None:
    """Verify every prompt is answered in order, then the session end is awaited."""
    child = _child([0, 0, 0, 0, 0])
    assert device_actions._send_reboot_command(child, "test-pass", 9) is True
    assert child.expect.call_args_list == [
        *(call(prompt) for prompt in PROMPTS),
        call([pexpect.EOF, pexpect.TIMEOUT], timeout=9),
    ]
    assert child.sendline.call_args_list == [
        call("test-pass"),
        call("debug"),
        call("debug"),
        call("reboot"),
    ]


@pytest.mark.parametrize("error", [pexpect.TIMEOUT, pexpect.EOF])
@pytest.mark.parametrize("failing_step", range(len(PROMPTS)))
def test_send_reboot_command_stops_before_reboot(
    failing_step: int, error: type[Exception]
) -> None:
    """Verify a missing prompt raises and ``reboot`` is never sent."""
    child = _child([0] * failing_step + [error("no prompt")])
    with pytest.raises(error):
        device_actions._send_reboot_command(child, "test-pass", 5)
    assert call("reboot") not in child.sendline.call_args_list


def test_send_reboot_command_quiet_session_is_unconfirmed() -> None:
    """Verify a session still open after ``reboot`` is reported as False."""
    child = _child([0, 0, 0, 0, 1])
    assert device_actions._send_reboot_command(child, "test-pass", 5) is False
    assert call("reboot") in child.sendline.call_args_list


def test_ssh_args_put_options_before_destination() -> None:
    """Options precede ``--`` and the destination is always last."""
    args = device_actions._ssh_args("test-user", "192.168.1.50", 5)
    assert args[-2:] == ["--", "test-user@192.168.1.50"]
    assert "StrictHostKeyChecking=accept-new" in args
    assert "ConnectTimeout=5" in args
    assert "NumberOfPasswordPrompts=1" in args


def test_invoke_phone_reboot_confirmed(mock_spawn: MagicMock) -> None:
    """Verify a session that ends after ``reboot`` counts as a reboot."""
    child = _child([0, 0, 0, 0, 0])
    mock_spawn.return_value = child
    assert (
        device_actions._invoke_phone_reboot(
            "192.168.1.50", "test-user", "test-pass", timeout=7
        )
        is True
    )
    assert child.expect.call_args == call(
        [pexpect.EOF, pexpect.TIMEOUT],
        timeout=device_actions._DISCONNECT_TIMEOUT,
    )
    mock_spawn.assert_called_once_with(
        command="ssh",
        args=device_actions._ssh_args("test-user", "192.168.1.50", 7),
        encoding="utf-8",
        timeout=7,
    )
    child.close.assert_called_once_with(force=True)


def test_invoke_phone_reboot_unconfirmed(
    mock_spawn: MagicMock, caplog: pytest.LogCaptureFixture
) -> None:
    """Verify a session that goes quiet after ``reboot`` isn't a success."""
    child = _child([0, 0, 0, 0, 1])
    mock_spawn.return_value = child
    expected = (
        r"Sent reboot to 192\.168\.1\.50, but the phone didn't disconnect "
        rf"within {device_actions._DISCONNECT_TIMEOUT}s\. "
        r"Check whether it restarted\."
    )
    with pytest.raises(RebootUnconfirmedError, match=expected):
        device_actions._invoke_phone_reboot(
            "192.168.1.50", "test-user", "test-pass"
        )
    child.close.assert_called_once_with(force=True)
    assert "Successfully" not in caplog.text
    assert "test-pass" not in caplog.text


@pytest.mark.parametrize("error", [pexpect.TIMEOUT, pexpect.EOF])
@pytest.mark.parametrize("failing_step", range(len(PROMPTS)))
def test_invoke_phone_reboot_fails_before_reboot(
    mock_spawn: MagicMock,
    caplog: pytest.LogCaptureFixture,
    failing_step: int,
    error: type[Exception],
) -> None:
    """Unreachable, wrong password, or unexpected prompt returns False."""
    child = _child([0] * failing_step + [error("no prompt")])
    mock_spawn.return_value = child
    assert not device_actions._invoke_phone_reboot(
        "192.168.1.50", "test-user", "test-pass"
    )
    assert "192.168.1.50" in caplog.text
    assert "test-pass" not in caplog.text
    child.close.assert_called_once_with(force=True)


@pytest.mark.parametrize(
    "error",
    [OSError("ssh not found"), pexpect.ExceptionPexpect("spawn failed")],
)
def test_invoke_phone_reboot_spawn_failure(
    mock_spawn: MagicMock, error: Exception
) -> None:
    """Verify that if ssh can't start there is nothing to close and False is returned."""
    mock_spawn.side_effect = error
    assert not device_actions._invoke_phone_reboot(
        "192.168.1.50", "test-user", "test-pass"
    )


def test_invoke_phone_reboot_session_error(mock_spawn: MagicMock) -> None:
    """Other pexpect errors mid-session return False and still close ssh."""
    child = _child([pexpect.ExceptionPexpect("read failed")])
    mock_spawn.return_value = child
    assert not device_actions._invoke_phone_reboot(
        "192.168.1.50", "test-user", "test-pass"
    )
    child.close.assert_called_once_with(force=True)


def test_invoke_phone_reboot_ignores_close_errors(
    mock_spawn: MagicMock,
) -> None:
    """Verify a failure while closing ssh doesn't hide a successful reboot."""
    child = _child([0, 0, 0, 0, 0])
    child.close.side_effect = pexpect.ExceptionPexpect("could not terminate")
    mock_spawn.return_value = child
    assert device_actions._invoke_phone_reboot(
        "192.168.1.50", "test-user", "test-pass"
    )


@pytest.mark.parametrize(
    ("user", "password", "missing"),
    [
        ("", "test-pass", "ASTERISK_CLI_PHONE_SSH_USER"),
        ("test-user", "", "ASTERISK_CLI_PHONE_SSH_PASS"),
        ("  ", "test-pass", "ASTERISK_CLI_PHONE_SSH_USER"),
        ("test-user", "  ", "ASTERISK_CLI_PHONE_SSH_PASS"),
        (
            "  ",
            "  ",
            "ASTERISK_CLI_PHONE_SSH_USER and ASTERISK_CLI_PHONE_SSH_PASS",
        ),
    ],
)
def test_reboot_phone_requires_credentials(
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    user: str,
    password: str,
    missing: str,
) -> None:
    """Verify missing or empty credentials fail before any phone is contacted."""
    monkeypatch.setenv("ASTERISK_CLI_PHONE_SSH_USER", user)
    monkeypatch.setenv("ASTERISK_CLI_PHONE_SSH_PASS", password)
    get_settings.cache_clear()
    mocker.patch(
        "asterisk_phone_management.services.device_actions.search_for_extension"
    )
    mock_invoke = mocker.patch(
        "asterisk_phone_management.services.device_actions._invoke_phone_reboot"
    )
    with pytest.raises(AsteriskCliError, match=missing):
        reboot_phone("1001")
    mock_invoke.assert_not_called()


@pytest.mark.parametrize(("returncode", "expected"), [(0, True), (1, False)])
def test_is_asterisk_running(
    patch_module: Callable[..., None],
    mock_run: MagicMock,
    returncode: int,
    expected: bool,
) -> None:
    """Verify pgrep's exit code decides whether Asterisk is running."""
    _which(patch_module, "/usr/bin/pgrep")
    mock_run.return_value.returncode = returncode

    assert device_actions._is_asterisk_running() is expected
    assert mock_run.call_args.args[0] == ["/usr/bin/pgrep", "-x", "asterisk"]


def test_is_asterisk_running_missing_pgrep(
    patch_module: Callable[..., None],
) -> None:
    """Verify is asterisk running missing pgrep."""
    _which(patch_module, None)

    with pytest.raises(
        AsteriskCliError, match="The 'pgrep' command was not found"
    ):
        device_actions._is_asterisk_running()


def test_is_asterisk_running_oserror(
    patch_module: Callable[..., None], mock_run: MagicMock
) -> None:
    """Verify is asterisk running oserror."""
    _which(patch_module, "/usr/bin/pgrep")
    mock_run.side_effect = OSError("Execution error")

    with pytest.raises(AsteriskCliError, match="Failed to execute pgrep"):
        device_actions._is_asterisk_running()


@pytest.mark.usefixtures("asterisk_installed")
def test_reload_asterisk_module_success(mock_run: MagicMock) -> None:
    """Verify reload asterisk module success."""
    device_actions.reload_asterisk_module("sip reload", "SIP configuration")
    mock_run.assert_called_once_with(
        ["/usr/sbin/asterisk", "-rx", "sip reload"],
        check=True,
        capture_output=True,
        text=True,
    )


def test_reload_asterisk_module_missing_binary(
    patch_module: Callable[..., None],
) -> None:
    """Verify reload asterisk module missing binary."""
    _which(patch_module, None)

    with pytest.raises(
        AsteriskCliError, match="The 'asterisk' command was not found"
    ):
        device_actions.reload_asterisk_module(
            "sip reload", "SIP configuration"
        )


@pytest.mark.usefixtures("asterisk_installed")
def test_reload_asterisk_module_failure(mock_run: MagicMock) -> None:
    """Verify reload asterisk module failure."""
    mock_run.side_effect = subprocess.CalledProcessError(
        1, "cmd", stderr="Reload error"
    )

    with pytest.raises(
        AsteriskServiceError, match="Failed to reload SIP configuration"
    ):
        device_actions.reload_asterisk_module(
            "sip reload", "SIP configuration"
        )


def test_reload_asterisk_full_flow(mocker: MockerFixture) -> None:
    """Verify reload asterisk full flow."""
    mocker.patch(
        "asterisk_phone_management.services.device_actions._is_asterisk_running",
        return_value=True,
    )
    mock_reload_mod = mocker.patch(
        "asterisk_phone_management.services.device_actions.reload_asterisk_module"
    )

    device_actions.reload_asterisk()

    assert mock_reload_mod.call_args_list == [
        mocker.call(
            command="voicemail reload", friendly_name="voicemail configuration"
        ),
        mocker.call(command="sip reload", friendly_name="SIP configuration"),
        mocker.call(command="dialplan reload", friendly_name="dialplan"),
    ]


def test_reload_asterisk_not_running(mocker: MockerFixture) -> None:
    """Verify reload asterisk not running."""
    mocker.patch(
        "asterisk_phone_management.services.device_actions._is_asterisk_running",
        return_value=False,
    )

    with pytest.raises(AsteriskServiceError, match="Asterisk is not running"):
        device_actions.reload_asterisk()


@pytest.mark.usefixtures("asterisk_installed")
def test_get_active_calls_parsing(mock_run: MagicMock) -> None:
    """Verify get active calls parsing."""
    raw_output = (
        "SIP/SEP112233445566-00000001!default!1001!1!Up!Dial!SIP/SEP2!1002!Alice!!DOCUMENTATION!120!SIP/SEP2-00000002\n"
        "invalid!line\n"
    )
    mock_run.return_value.stdout = raw_output

    calls = device_actions.get_active_calls()

    assert len(calls) == 1
    call = calls[0]
    assert call.channel == "SIP/SEP112233445566-00000001"
    assert call.extension == "1001"
    assert call.duration == "120"


@pytest.mark.usefixtures("asterisk_installed")
def test_get_active_calls_called_process_error(mock_run: MagicMock) -> None:
    """Verify get active calls called process error."""
    mock_run.side_effect = subprocess.CalledProcessError(1, "cmd")
    assert device_actions.get_active_calls() == []


@pytest.mark.usefixtures("asterisk_installed")
def test_get_active_calls_file_not_found(mock_run: MagicMock) -> None:
    """Verify get active calls file not found."""
    mock_run.side_effect = FileNotFoundError("Not found")
    assert device_actions.get_active_calls() == []


@pytest.mark.usefixtures("asterisk_installed")
def test_get_active_calls_empty_line(mock_run: MagicMock) -> None:
    """Verify get active calls empty line."""
    raw_output = (
        "SIP/SEP112233445566-00000001!default!1001!1!Up!Dial!SIP/SEP2!1002!Alice!!DOCUMENTATION!120!SIP/SEP2-00000002\n"
        "\n"  # Creates an explicitly empty string when split by \n
        "SIP/SEP223344556677-00000002!default!1002!1!Up!Dial!SIP/SEP1!1001!Bob!!DOCUMENTATION!120!\n"
    )
    mock_run.return_value.stdout = raw_output
    calls = device_actions.get_active_calls()

    assert len(calls) == 2


@pytest.mark.usefixtures("phone_credentials")
def test_reboot_phone_flow(mocker: MockerFixture) -> None:
    """Verify reboot phone flow."""
    mocker.patch(
        "asterisk_phone_management.services.device_actions.search_for_extension",
        return_value=["match"],
    )
    mocker.patch(
        "asterisk_phone_management.services.device_actions.get_mac_from_ext",
        return_value="112233445566",
    )
    mocker.patch(
        "asterisk_phone_management.services.device_actions._get_ip_address",
        return_value="192.168.1.50",
    )
    mock_invoke = mocker.patch(
        "asterisk_phone_management.services.device_actions._invoke_phone_reboot",
        return_value=True,
    )

    device_actions.reboot_phone("1001")

    mock_invoke.assert_called_once_with(
        ip_address="192.168.1.50",
        username="test-user",
        password="test-pass",
    )


@pytest.mark.usefixtures("phone_credentials")
def test_reboot_phone_failure(mocker: MockerFixture) -> None:
    """Verify reboot phone failure."""
    mocker.patch(
        "asterisk_phone_management.services.device_actions.search_for_extension",
        return_value=["match"],
    )
    mocker.patch(
        "asterisk_phone_management.services.device_actions.get_mac_from_ext",
        return_value="112233445566",
    )
    mocker.patch(
        "asterisk_phone_management.services.device_actions._get_ip_address",
        return_value="192.168.1.100",
    )
    mocker.patch(
        "asterisk_phone_management.services.device_actions._invoke_phone_reboot",
        return_value=False,
    )

    with pytest.raises(
        DeviceCommunicationError, match="Failed to deliver reboot command"
    ):
        device_actions.reboot_phone("1001")


@pytest.mark.usefixtures("phone_credentials")
def test_reboot_phone_unconfirmed_raises(
    mocker: MockerFixture, mock_spawn: MagicMock
) -> None:
    """Verify a phone that stays connected after ``reboot`` is an error."""
    mocker.patch.object(
        device_actions, "search_for_extension", return_value=["match"]
    )
    mocker.patch.object(
        device_actions, "get_mac_from_ext", return_value="112233445566"
    )
    mocker.patch.object(
        device_actions, "_get_ip_address", return_value="192.168.1.50"
    )
    mock_spawn.return_value = _child([0, 0, 0, 0, 1])

    with pytest.raises(DeviceCommunicationError, match="didn't disconnect"):
        device_actions.reboot_phone("1001")


def test_reboot_phone_rejects_invalid_extension(mocker: MockerFixture) -> None:
    """Verify a partial extension is rejected before any phone is looked up."""
    mock_search = mocker.patch(
        "asterisk_phone_management.services.device_actions.search_for_extension"
    )
    with pytest.raises(AsteriskCliError, match="4 digits"):
        device_actions.reboot_phone("1")
    mock_search.assert_not_called()


def test_asterisk_binary_found(patch_module: Callable[..., None]) -> None:
    """Verify the full path from ``shutil.which`` is returned."""
    _which(patch_module, "/usr/sbin/asterisk")
    assert device_actions._asterisk_binary() == "/usr/sbin/asterisk"


def test_get_ip_address_without_asterisk(
    patch_module: Callable[..., None], mock_run: MagicMock
) -> None:
    """Verify a missing asterisk command is reported, not a raw FileNotFoundError."""
    _which(patch_module, None)
    with pytest.raises(AsteriskCliError, match="'asterisk' command was not"):
        device_actions._get_ip_address("112233445566")
    mock_run.assert_not_called()


def test_get_active_calls_without_asterisk(
    patch_module: Callable[..., None], mock_run: MagicMock
) -> None:
    """Verify the live calls view shows nothing instead of crashing."""
    _which(patch_module, None)
    assert device_actions.get_active_calls() == []
    mock_run.assert_not_called()
