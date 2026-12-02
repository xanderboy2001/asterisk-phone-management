"""Unit tests for main function."""

import logging
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from asterisk_phone_management import main as main_module
from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.core.settings import get_settings
from asterisk_phone_management.main import (
    _parse_args,
    ensure_required_paths,
    main,
)


@pytest.fixture
def mock_select(patch_module: Callable[..., None]) -> MagicMock:
    """Replace the menu prompt, ``questionary.select``, for main.py only.

    Returns:
        The mock that stands in for ``questionary.select``.
    """
    select = MagicMock()
    patch_module(main_module, "questionary", select=select)
    return select


def test_parse_args_default() -> None:
    """Verify parse args default."""
    args_default = _parse_args([])
    assert args_default.verbose is False


def test_parse_args_verbose() -> None:
    """Verify parse args verbose."""
    args_default = _parse_args(["-v"])
    assert args_default.verbose is True


@pytest.mark.usefixtures("mock_asterisk_env")
def test_ensure_required_paths_success(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify nothing is reported missing when every file exists."""
    ensure_required_paths()

    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []


def test_ensure_required_paths_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify missing configured files are reported together."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ASTERISK_CLI_ETC", str(tmp_path / "etc"))
    monkeypatch.setenv(
        "ASTERISK_CLI_TFTPBOOT",
        str(tmp_path / "tftp"),
    )
    get_settings.cache_clear()

    try:
        with pytest.raises(
            FileNotFoundError,
            match="Missing 4 required file",
        ):
            ensure_required_paths()
    finally:
        get_settings.cache_clear()


def test_main_missing_files_exits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
) -> None:
    """Verify missing configured files stop the CLI with exit code one."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ASTERISK_CLI_ETC", str(tmp_path / "etc"))
    monkeypatch.setenv(
        "ASTERISK_CLI_TFTPBOOT",
        str(tmp_path / "tftp"),
    )
    get_settings.cache_clear()
    mocker.patch(
        "asterisk_phone_management.main._parse_args",
        return_value=mocker.MagicMock(verbose=False),
    )

    try:
        with pytest.raises(SystemExit) as exc_info:
            main()

        assert exc_info.value.code == 1
    finally:
        get_settings.cache_clear()


@pytest.mark.usefixtures("mock_asterisk_env")
def test_main_menu_loop_execution(
    mocker: MockerFixture,
    mock_select: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify every kind of error is handled and the menu keeps running (F-16)."""
    mocker.patch("asterisk_phone_management.main.ensure_required_paths")
    mocker.patch(
        "asterisk_phone_management.main._parse_args",
        return_value=mocker.MagicMock(verbose=True),
    )

    action_normal = mocker.MagicMock()
    action_keyboard_interrupt = mocker.MagicMock(side_effect=KeyboardInterrupt)
    action_asterisk_error = mocker.MagicMock(
        side_effect=AsteriskCliError("Custom error")
    )
    action_general_error = mocker.MagicMock(
        side_effect=Exception("Unknown execution error")
    )

    mock_select.return_value.ask.side_effect = [
        action_normal,
        action_keyboard_interrupt,
        action_asterisk_error,
        action_general_error,
        "exit",
    ]

    main()

    assert mock_select.return_value.ask.call_count == 5
    assert action_normal.call_count == 1
    assert action_keyboard_interrupt.call_count == 1
    assert action_asterisk_error.call_count == 1
    assert action_general_error.call_count == 1
    assert "menu is still running" in caplog.text
    assert "Unknown execution error" in caplog.text


def test_main_menu_cancelled_none(
    mocker: MockerFixture, mock_select: MagicMock
) -> None:
    """Verify Ctrl+C at the menu (None) exits after one prompt."""
    mocker.patch("asterisk_phone_management.main.ensure_required_paths")
    mocker.patch(
        "asterisk_phone_management.main._parse_args",
        return_value=mocker.MagicMock(verbose=False),
    )
    mock_select.return_value.ask.return_value = None

    main()

    mock_select.return_value.ask.assert_called_once_with()


def test_main_menu_keyboard_interrupt(
    mocker: MockerFixture, mock_select: MagicMock
) -> None:
    """Verify main menu keyboard interrupt."""
    mocker.patch("asterisk_phone_management.main.ensure_required_paths")
    mocker.patch(
        "asterisk_phone_management.main._parse_args",
        return_value=mocker.MagicMock(verbose=False),
    )
    mock_select.return_value.ask.side_effect = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        main()


def test_main_invalid_settings_exits_cleanly(
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    mock_select: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify invalid configuration stops startup before the menu is opened."""
    monkeypatch.setenv("ASTERISK_CLI_SIP_SECRET_MODE", "invalid")
    get_settings.cache_clear()
    mocker.patch(
        "asterisk_phone_management.main._parse_args",
        return_value=mocker.MagicMock(verbose=False),
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    assert "sip_secret_mode" in caplog.text
    mock_select.assert_not_called()
