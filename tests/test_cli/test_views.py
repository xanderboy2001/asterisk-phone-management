"""Unit tests for Rich table generation and view rendering functions."""

import pytest
from pytest_mock import MockerFixture
from rich.console import Console
from rich.table import Table

from asterisk_phone_management.cli import views
from asterisk_phone_management.cli.views import (
    _format_duration,
    _generate_call_table,
    print_phone_table,
    view_active_calls,
)
from asterisk_phone_management.schemas.models import (
    ActiveCall,
    Phone,
    Voicemail,
)


def test_format_duration() -> None:
    """Verify format duration."""
    assert _format_duration("45") == "00:45"
    assert _format_duration("125") == "02:05"
    assert _format_duration("3665") == "01:01:05"
    assert _format_duration("invalid") == "invalid"


def test_generate_call_table_empty() -> None:
    """Verify generate call table empty."""
    table = _generate_call_table([])
    assert isinstance(table, Table)
    assert table.row_count == 1


def test_generate_call_table_with_calls(
    sample_active_call: ActiveCall,
) -> None:
    """Verify generate call table with calls."""
    table = _generate_call_table([sample_active_call])
    assert table.row_count == 1

    call_no_name = ActiveCall(
        channel="SIP/SEP112233445566-00000001",
        context="default",
        extension="1001",
        priority="1",
        state="Up",
        application="Dial",
        data="SIP/SEP112233445566",
        caller_id_num="1002",
        caller_id_name="",
        account_code="",
        ama_flags="DOCUMENTATION",
        duration="125",
        bridged_channel="",
    )
    table_no_name = _generate_call_table([call_no_name])
    assert table_no_name.row_count == 1


@pytest.fixture
def wide_console(monkeypatch: pytest.MonkeyPatch) -> None:
    """Print plain text wide enough that no table cell wraps."""
    monkeypatch.setattr(
        views, "console", Console(width=200, color_system=None)
    )


@pytest.mark.usefixtures("wide_console")
def test_print_phone_table_renders(
    sample_phone: Phone,
    sample_voicemail: Voicemail,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify every phone and voicemail value is printed under its header."""
    print_phone_table(sample_phone, sample_voicemail)

    out = capsys.readouterr().out
    for text in (
        "Extension",
        "MAC Address",
        "Caller ID",
        "Voicemail Name",
        "Voicemail Email",
        sample_phone.extension,
        sample_phone.mac_address,
        sample_phone.caller_id,
        sample_voicemail.name,
        sample_voicemail.email,
    ):
        assert text in out


@pytest.mark.usefixtures("wide_console")
def test_print_phone_table_without_voicemail(
    sample_phone: Phone, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify the voicemail columns are left out when there is no voicemail."""
    print_phone_table(sample_phone)

    out = capsys.readouterr().out
    assert sample_phone.mac_address in out
    assert "Voicemail" not in out


def test_view_active_calls_keyboard_interrupt(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify one refresh is drawn, then Ctrl+C on the next poll exits cleanly."""
    monkeypatch.setattr(views, "_REFRESH_SECONDS", 0)
    mock_calls = mocker.patch(
        "asterisk_phone_management.cli.views.get_active_calls",
        side_effect=[[], KeyboardInterrupt],
    )
    mock_live = mocker.patch("asterisk_phone_management.cli.views.Live")

    view_active_calls()

    assert mock_calls.call_count == 2
    live = mock_live.return_value.__enter__.return_value
    live.update.assert_called_once()


@pytest.mark.usefixtures("wide_console")
def test_print_phone_table_without_caller_id(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify the caller ID column is left out when the phone has none."""
    print_phone_table(
        Phone(extension="1001", mac_address="AABBCCDDEEFF", caller_id="")
    )

    out = capsys.readouterr().out
    assert "AABBCCDDEEFF" in out
    assert "Caller ID" not in out
