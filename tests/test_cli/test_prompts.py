"""Unit tests for interactive CLI prompts."""

from pathlib import Path

import pytest
from pytest_mock import MockerFixture

from asterisk_phone_management.cli.prompts import (
    _validate_vm_email,
    ask,
    prompt_search_method,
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
from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.schemas.models import ConfigMatch


def test_read_extension_success(mocker: MockerFixture) -> None:
    """Verify read extension success."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = "1234"

    assert read_extension() == "1234"


def test_read_extension_cancelled(mocker: MockerFixture) -> None:
    """Verify read extension cancelled."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_extension()


def test_read_mac_addr_normalization(mocker: MockerFixture) -> None:
    """Verify read mac addr normalization."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = "aa:bb:cc:dd:ee:ff"

    assert read_mac_addr() == "AABBCCDDEEFF"


def test_read_mac_addr_cancelled(mocker: MockerFixture) -> None:
    """Verify read mac addr cancelled."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = None
    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_mac_addr()


def test_read_caller_id_formatting(mocker: MockerFixture) -> None:
    """Verify read caller id formatting."""
    mock_text = mocker.patch("questionary.text")

    mock_text.return_value.ask.return_value = '"John Doe"'
    assert read_caller_id("1001") == '"John Doe" <1001>'

    mock_text.return_value.ask.return_value = '"John Doe" <1001>'
    assert read_caller_id("1001") == '"John Doe" <1001>'


def test_read_caller_id_cancelled(mocker: MockerFixture) -> None:
    """Verify read caller id cancelled."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_caller_id("1001")


def test_read_name_success(mocker: MockerFixture) -> None:
    """Verify read name success."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = "  Jane Doe  "
    assert read_name() == "Jane Doe"


def test_read_name_cancelled(mocker: MockerFixture) -> None:
    """Verify read name cancelled."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_name()


def test_read_email_success(mocker: MockerFixture) -> None:
    """Verify read email success."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = "  jane@example.com  "
    assert read_email() == "jane@example.com"


def test_read_email_cancelled(mocker: MockerFixture) -> None:
    """Verify read email cancelled."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_email()


def test_read_new_password_success(mocker: MockerFixture) -> None:
    """Verify read new password success."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = "1234"

    assert read_new_password("9999") == "1234"


def test_read_new_password_empty_raises_error(mocker: MockerFixture) -> None:
    """Verify read new password empty raises error."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = ""

    with pytest.raises(AsteriskCliError, match="No password provided"):
        read_new_password("1001")


def test_read_search_query(mocker: MockerFixture) -> None:
    """Verify read search query."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = "test"

    assert read_search_query() == "test"


def test_read_search_query_empty_raises_error(mocker: MockerFixture) -> None:
    """Verify read search query empty raises error."""
    mock_text = mocker.patch("questionary.text")
    mock_text.return_value.ask.return_value = ""

    with pytest.raises(AsteriskCliError, match="No search query provided"):
        read_search_query()


def test_prompt_search_method_success(mocker: MockerFixture) -> None:
    """Verify prompt search method success."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = "ext"

    assert prompt_search_method() == "ext"


def test_prompt_search_method_cancelled(mocker: MockerFixture) -> None:
    """Verify prompt search method cancelled."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = None

    with pytest.raises((AsteriskCliError, KeyboardInterrupt)):
        prompt_search_method()


def test_prompt_use_voicemail_bool(mocker: MockerFixture) -> None:
    """Verify prompt use voicemail bool."""
    mock_confirm = mocker.patch("questionary.confirm")
    mock_confirm.return_value.ask.return_value = True

    assert prompt_use_voicemail() is True


def test_prompt_use_voicemail_cancelled(mocker: MockerFixture) -> None:
    """Verify prompt use voicemail cancelled."""
    mock_confirm = mocker.patch("questionary.confirm")
    mock_confirm.return_value.ask.side_effect = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        prompt_use_voicemail()


def test_prompt_use_voicemail_cancelled_none(mocker: MockerFixture) -> None:
    """Ctrl+C (None) at the voicemail prompt cancels the operation."""
    mock_confirm = mocker.patch("questionary.confirm")
    mock_confirm.return_value.ask.return_value = None
    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        prompt_use_voicemail()


def test_prompt_select_caller_id_all(mocker: MockerFixture) -> None:
    """Test prompt_select_caller_id returns all matches when 'all' is chosen."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = "all"

    matches = [
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=5,
            matched_text='callerid="John" <1001>',
        ),
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=10,
            matched_text='callerid="Jane" <1001>',
        ),
    ]

    result = prompt_select_caller_id(matches)

    assert result == matches


def test_prompt_select_caller_id_cancel(mocker: MockerFixture) -> None:
    """Test prompt_select_caller_id raises on cancel."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = "cancel"

    matches = [
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=5,
            matched_text='callerid="John" <1001>',
        )
    ]

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        prompt_select_caller_id(matches)


def test_prompt_select_caller_id_cancel_none(mocker: MockerFixture) -> None:
    """Test prompt_select_caller_id raises on None (user cancelled)."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = None

    matches = [
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=5,
            matched_text='callerid="John" <1001>',
        )
    ]

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        prompt_select_caller_id(matches)


def test_prompt_select_caller_id_specific(mocker: MockerFixture) -> None:
    """Test prompt_select_caller_id returns user-selected matches."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = "select"

    matches = [
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=5,
            matched_text='callerid="John" <1001>',
        ),
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=10,
            matched_text='callerid="Jane" <1001>',
        ),
    ]

    mock_checkbox = mocker.patch("questionary.checkbox")
    mock_checkbox.return_value.ask.return_value = [matches[0]]

    result = prompt_select_caller_id(matches)

    assert result == [matches[0]]


def test_prompt_select_caller_id_specific_cancelled(
    mocker: MockerFixture,
) -> None:
    """Test prompt_select_caller_id raises when user cancels checkbox."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = "select"

    mock_checkbox = mocker.patch("questionary.checkbox")
    mock_checkbox.return_value.ask.return_value = None

    matches = [
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=5,
            matched_text='callerid="John" <1001>',
        )
    ]

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        prompt_select_caller_id(matches)


def test_ask_returns_typed_answer(mocker: MockerFixture) -> None:
    """Verify an answer of the expected type is returned unchanged."""
    question = mocker.MagicMock()
    question.ask.return_value = "1234"
    assert ask(question, str) == "1234"


def test_ask_cancel_raises_keyboard_interrupt(mocker: MockerFixture) -> None:
    """Verify a cancelled prompt (None) raises KeyboardInterrupt."""
    question = mocker.MagicMock()
    question.ask.return_value = None
    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        ask(question, str)


def test_ask_wrong_type_raises(mocker: MockerFixture) -> None:
    """Verify an answer of the wrong type raises AsteriskCliError."""
    question = mocker.MagicMock()
    question.ask.return_value = 42
    with pytest.raises(AsteriskCliError, match="Unexpected answer type: int"):
        ask(question, str)


@pytest.mark.parametrize(
    ("email", "expected"),
    [
        ("jane@example.com", True),
        ("jane,x@example.com", False),
        ("jane|x@example.com", False),
        ("not-an-email", False),
    ],
)
def test_validate_vm_email(email: str, expected: bool) -> None:
    """Emails must be well-formed and safe for voicemail.conf."""
    assert (_validate_vm_email(email) is True) == expected


def test_prompt_search_method_wording_fits_remove_and_replace(
    mocker: MockerFixture,
) -> None:
    """Replace uses this prompt too, so it mustn't talk about deleting."""
    mock_select = mocker.patch("questionary.select")
    mock_select.return_value.ask.return_value = "ext"

    prompt_search_method()

    kwargs = mock_select.call_args.kwargs
    texts = [
        kwargs["message"],
        *(choice.description or "" for choice in kwargs["choices"]),
    ]
    assert not any("delete" in text.lower() for text in texts)
