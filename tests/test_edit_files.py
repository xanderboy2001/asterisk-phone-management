"""Unit tests for the edit_files command utility."""

import subprocess
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from asterisk_phone_management import edit_files as edit_files_module
from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
    FileTransactionError,
)
from asterisk_phone_management.core.settings import get_settings
from asterisk_phone_management.edit_files import edit_files

SPACED_EDITOR = "/opt/My Editor/bin/ed"


@pytest.fixture
def installed(patch_module: Callable[..., None]) -> set[str]:
    """Pretend only the commands in the returned set are installed.

    Tests can remove commands from the set to simulate missing editors.

    Returns:
        The mutable set of installed commands.
    """
    commands = {"nvim", "vim", "nano", "code", SPACED_EDITOR}

    def _which(cmd: str) -> str | None:
        """Resolve a command against the fake set of installed programs.

        Args:
            cmd: The command to check.

        Returns:
            The command's fake path, or None if it isn't installed.
        """
        if cmd not in commands:
            return None
        return cmd if cmd.startswith("/") else f"/usr/bin/{cmd}"

    patch_module(edit_files_module, "shutil", which=_which)
    return commands


@pytest.fixture
def mock_select(patch_module: Callable[..., None]) -> MagicMock:
    """Replace the file prompt, ``questionary.select``, for edit_files only.

    Returns:
        The mock that stands in for ``questionary.select``.
    """
    select = MagicMock()
    patch_module(edit_files_module, "questionary", select=select)
    return select


@pytest.fixture
def mock_run(patch_module: Callable[..., None]) -> MagicMock:
    """Replace ``subprocess.run`` as seen by edit_files only.

    Returns:
        The mock that stands in for ``subprocess.run``.
    """
    run = MagicMock()
    patch_module(edit_files_module, "subprocess", run=run)
    return run


@pytest.fixture
def sip_conf(
    mock_asterisk_env: dict[str, Path], mock_select: MagicMock
) -> Path:
    """Choose sip.conf at the file prompt.

    Returns:
        The test sip.conf path.
    """
    path = mock_asterisk_env["sip_conf"]
    mock_select.return_value.ask.return_value = path
    return path


def _set_editor(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    """Set or unset $EDITOR for one test.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        value: The value to use, or None to unset it.
    """
    if value is None:
        monkeypatch.delenv("EDITOR", raising=False)
    else:
        monkeypatch.setenv("EDITOR", value)
    get_settings.cache_clear()


def _run_editor(mock_run: MagicMock) -> list[str]:
    """Run edit_files with the editor mocked and return its command line.

    Args:
        mock_run: The ``mock_run`` fixture.

    Returns:
        The argument list the editor was started with.
    """
    edit_files()
    mock_run.assert_called_once()
    assert mock_run.call_args.kwargs.get("check") is True
    return list(mock_run.call_args.args[0])


@pytest.mark.usefixtures("installed")
def test_uses_editor_from_env(
    sip_conf: Path, mock_run: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a plain $EDITOR command opens the chosen file."""
    _set_editor(monkeypatch, "nano")

    argv = _run_editor(mock_run)

    assert Path(argv[0]).name == "nano"
    assert argv[1:] == [str(sip_conf)]


@pytest.mark.usefixtures("installed")
def test_editor_with_arguments(
    sip_conf: Path, mock_run: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """$EDITOR arguments are passed before the file path."""
    _set_editor(monkeypatch, "code --wait")

    argv = _run_editor(mock_run)

    assert Path(argv[0]).name == "code"
    assert argv[1:] == ["--wait", str(sip_conf)]


@pytest.mark.usefixtures("installed")
def test_editor_quoted_path_with_spaces(
    sip_conf: Path, mock_run: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a quoted editor path containing spaces is one command."""
    _set_editor(monkeypatch, f'"{SPACED_EDITOR}" -w')

    argv = _run_editor(mock_run)

    assert argv == [SPACED_EDITOR, "-w", str(sip_conf)]


@pytest.mark.usefixtures("installed")
@pytest.mark.parametrize(
    "editor",
    [None, "", "   ", "not-installed --flag", 'vim "unclosed'],
    ids=["unset", "empty", "blank", "not-installed", "bad-quoting"],
)
def test_unusable_editor_falls_back_to_nvim(
    sip_conf: Path,
    mock_run: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    editor: str | None,
) -> None:
    """Verify an unset, empty, missing, or unparsable $EDITOR is skipped."""
    _set_editor(monkeypatch, editor)

    argv = _run_editor(mock_run)

    assert Path(argv[0]).name == "nvim"
    assert argv[1:] == [str(sip_conf)]


@pytest.mark.parametrize(
    ("missing", "expected"),
    [({"nvim"}, "vim"), ({"nvim", "vim"}, "nano")],
    ids=["no-nvim", "no-nvim-or-vim"],
)
@pytest.mark.usefixtures("sip_conf")
def test_fallback_order(
    installed: set[str],
    mock_run: MagicMock,
    monkeypatch: pytest.MonkeyPatch,
    missing: set[str],
    expected: str,
) -> None:
    """Verify behavior without $EDITOR, nvim, vim, and nano are tried in that order."""
    installed -= missing
    _set_editor(monkeypatch, None)

    argv = _run_editor(mock_run)

    assert Path(argv[0]).name == expected


@pytest.mark.usefixtures("sip_conf")
def test_no_editor_found(
    installed: set[str], mock_run: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify behavior with no usable editor, nothing is run and the user is told."""
    installed.clear()
    _set_editor(monkeypatch, "code --wait")

    with pytest.raises(AsteriskCliError, match="No valid editor found"):
        edit_files()

    mock_run.assert_not_called()


@pytest.mark.usefixtures("installed")
def test_editor_failure_rolls_back(
    sip_conf: Path, mock_run: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify that if the editor exits with an error, the file is restored."""
    _set_editor(monkeypatch, None)
    original = sip_conf.read_text(encoding="utf-8")

    def _break_then_fail(*_args: object, **_kwargs: object) -> None:
        """Modify the file and simulate and editor failure.

        Raises:
            CalledProcessError: Always, as a failing editor would.
        """
        sip_conf.write_text("broken", encoding="utf-8")
        raise subprocess.CalledProcessError(1, "nvim")

    mock_run.side_effect = _break_then_fail

    with pytest.raises(
        FileTransactionError, match=r"Editor session for .* failed"
    ):
        edit_files()

    assert sip_conf.read_text(encoding="utf-8") == original


@pytest.mark.usefixtures("installed")
def test_ctrl_c_in_editor_rolls_back(
    sip_conf: Path, mock_run: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl+C while editing propagates and restores the file."""
    _set_editor(monkeypatch, None)
    original = sip_conf.read_text(encoding="utf-8")

    def _break_then_interrupt(*_args: object, **_kwargs: object) -> None:
        """Modify the file and simulate an interrupted editor.

        Raises:
            KeyboardInterrupt: Always, as a Ctrl+C in the editor would.
        """
        sip_conf.write_text("broken", encoding="utf-8")
        raise KeyboardInterrupt

    mock_run.side_effect = _break_then_interrupt

    with pytest.raises(KeyboardInterrupt):
        edit_files()

    assert sip_conf.read_text(encoding="utf-8") == original


def test_no_file_selected(mock_select: MagicMock, mock_run: MagicMock) -> None:
    """Verify cancelling the file prompt cancels the operation."""
    mock_select.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt):
        edit_files()

    mock_run.assert_not_called()
