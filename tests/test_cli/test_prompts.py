"""Unit tests for interactive CLI prompts."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from asterisk_phone_management.cli import prompts
from asterisk_phone_management.cli.prompts import (
    _validate_vm_email,
    ask,
    prompt_search_method,
    prompt_select_call_forwarding_definition,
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
from asterisk_phone_management.core.constants import CallForwardingDefinition
from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.schemas.models import ConfigMatch


@dataclass(frozen=True)
class FakeQuestionary:
    """The questionary prompt factories that prompts.py calls.

    Attributes:
        text: Stand-in for ``questionary.text``.
        select: Stand-in for ``questionary.select``.
        confirm: Stand-in for ``questionary.confirm``.
        checkbox: Stand-in for ``questionary.checkbox``.
    """

    text: MagicMock = field(default_factory=MagicMock)
    select: MagicMock = field(default_factory=MagicMock)
    confirm: MagicMock = field(default_factory=MagicMock)
    checkbox: MagicMock = field(default_factory=MagicMock)


@pytest.fixture
def fake_questionary(patch_module: Callable[..., None]) -> FakeQuestionary:
    """Replace questionary's prompts as seen by prompts.py only.

    ``questionary.Choice`` stays real, so choices can be inspected.

    Returns:
        The mocks standing in for each prompt factory.
    """
    fake = FakeQuestionary()
    patch_module(
        prompts,
        "questionary",
        text=fake.text,
        select=fake.select,
        confirm=fake.confirm,
        checkbox=fake.checkbox,
    )
    return fake


def test_read_extension_success(fake_questionary: FakeQuestionary) -> None:
    """Verify read extension success."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = "1234"

    assert read_extension() == "1234"


def test_read_extension_cancelled(fake_questionary: FakeQuestionary) -> None:
    """Verify read extension cancelled."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_extension()


def test_read_mac_addr_normalization(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify read mac addr normalization."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = "aa:bb:cc:dd:ee:ff"

    assert read_mac_addr() == "AABBCCDDEEFF"


def test_read_mac_addr_cancelled(fake_questionary: FakeQuestionary) -> None:
    """Verify read mac addr cancelled."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = None
    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_mac_addr()


def test_read_caller_id_formatting(fake_questionary: FakeQuestionary) -> None:
    """Verify read caller id formatting."""
    mock_text = fake_questionary.text

    mock_text.return_value.ask.return_value = '"John Doe"'
    assert read_caller_id("1001") == '"John Doe" <1001>'

    mock_text.return_value.ask.return_value = '"John Doe" <1001>'
    assert read_caller_id("1001") == '"John Doe" <1001>'


def test_read_caller_id_cancelled(fake_questionary: FakeQuestionary) -> None:
    """Verify read caller id cancelled."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_caller_id("1001")


def test_read_name_success(fake_questionary: FakeQuestionary) -> None:
    """Verify read name success."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = "  Jane Doe  "
    assert read_name() == "Jane Doe"


def test_read_name_cancelled(fake_questionary: FakeQuestionary) -> None:
    """Verify read name cancelled."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_name()


def test_read_email_success(fake_questionary: FakeQuestionary) -> None:
    """Verify read email success."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = "  jane@example.com  "
    assert read_email() == "jane@example.com"


def test_read_email_cancelled(fake_questionary: FakeQuestionary) -> None:
    """Verify read email cancelled."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        read_email()


def test_read_new_password_success(fake_questionary: FakeQuestionary) -> None:
    """Verify read new password success."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = "1234"

    assert read_new_password("9999") == "1234"


def test_read_new_password_empty_raises_error(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify read new password empty raises error."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = ""

    with pytest.raises(AsteriskCliError, match="No password provided"):
        read_new_password("1001")


def test_read_search_query(fake_questionary: FakeQuestionary) -> None:
    """Verify read search query."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = "test"

    assert read_search_query() == "test"


def test_read_search_query_empty_raises_error(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify read search query empty raises error."""
    mock_text = fake_questionary.text
    mock_text.return_value.ask.return_value = ""

    with pytest.raises(AsteriskCliError, match="No search query provided"):
        read_search_query()


def test_prompt_search_method_success(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify prompt search method success."""
    mock_select = fake_questionary.select
    mock_select.return_value.ask.return_value = "ext"

    assert prompt_search_method() == "ext"


def test_prompt_search_method_cancelled(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify Ctrl+C at the search method prompt cancels the operation."""
    mock_select = fake_questionary.select
    mock_select.return_value.ask.return_value = None

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        prompt_search_method()


def test_prompt_use_voicemail_bool(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify prompt use voicemail bool."""
    mock_confirm = fake_questionary.confirm
    mock_confirm.return_value.ask.return_value = True

    assert prompt_use_voicemail() is True


def test_prompt_use_voicemail_cancelled_none(
    fake_questionary: FakeQuestionary,
) -> None:
    """Ctrl+C (None) at the voicemail prompt cancels the operation."""
    mock_confirm = fake_questionary.confirm
    mock_confirm.return_value.ask.return_value = None
    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        prompt_use_voicemail()


def test_prompt_select_caller_id_all(
    fake_questionary: FakeQuestionary,
) -> None:
    """Test prompt_select_caller_id returns all matches when 'all' is chosen."""
    mock_select = fake_questionary.select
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


def test_prompt_select_caller_id_cancel(
    fake_questionary: FakeQuestionary,
) -> None:
    """Test prompt_select_caller_id raises on cancel."""
    mock_select = fake_questionary.select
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


def test_prompt_select_caller_id_cancel_none(
    fake_questionary: FakeQuestionary,
) -> None:
    """Test prompt_select_caller_id raises on None (user cancelled)."""
    mock_select = fake_questionary.select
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


def test_prompt_select_caller_id_specific(
    fake_questionary: FakeQuestionary,
) -> None:
    """Test prompt_select_caller_id returns user-selected matches."""
    mock_select = fake_questionary.select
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

    mock_checkbox = fake_questionary.checkbox
    mock_checkbox.return_value.ask.return_value = [matches[0]]

    result = prompt_select_caller_id(matches)

    assert result == [matches[0]]


def test_prompt_select_caller_id_specific_cancelled(
    fake_questionary: FakeQuestionary,
) -> None:
    """Test prompt_select_caller_id raises when user cancels checkbox."""
    mock_select = fake_questionary.select
    mock_select.return_value.ask.return_value = "select"

    mock_checkbox = fake_questionary.checkbox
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


def test_ask_returns_typed_answer() -> None:
    """Verify an answer of the expected type is returned unchanged."""
    question = MagicMock()
    question.ask.return_value = "1234"
    assert ask(question, str) == "1234"


def test_ask_cancel_raises_keyboard_interrupt() -> None:
    """Verify a cancelled prompt (None) raises KeyboardInterrupt."""
    question = MagicMock()
    question.ask.return_value = None
    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        ask(question, str)


def test_ask_wrong_type_raises() -> None:
    """Verify an answer of the wrong type raises AsteriskCliError."""
    question = MagicMock()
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
    fake_questionary: FakeQuestionary,
) -> None:
    """Replace uses this prompt too, so it mustn't talk about deleting."""
    mock_select = fake_questionary.select
    mock_select.return_value.ask.return_value = "ext"

    prompt_search_method()

    kwargs = mock_select.call_args.kwargs
    texts = [
        kwargs["message"],
        *(choice.description or "" for choice in kwargs["choices"]),
    ]
    assert not any("delete" in text.lower() for text in texts)


def test_prompt_search_method_mac(fake_questionary: FakeQuestionary) -> None:
    """Verify choosing MAC address returns the MAC search method."""
    fake_questionary.select.return_value.ask.return_value = "mac"

    assert prompt_search_method() == "mac"


def test_prompt_search_method_unknown_answer(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify an answer that isn't a known method is an error."""
    fake_questionary.select.return_value.ask.return_value = "bogus"

    with pytest.raises(AsteriskCliError, match="Unknown search method: bogus"):
        prompt_search_method()


def test_prompt_select_caller_id_specific_empty(
    fake_questionary: FakeQuestionary,
) -> None:
    """Verify selecting no entries cancels instead of updating nothing."""
    fake_questionary.select.return_value.ask.return_value = "select"
    fake_questionary.checkbox.return_value.ask.return_value = []
    matches = [
        ConfigMatch(
            file_path=Path("sip.conf"),
            line_number=5,
            matched_text='callerid="John" <1001>',
        )
    ]

    with pytest.raises(KeyboardInterrupt, match="Prompt cancelled by user"):
        prompt_select_caller_id(matches)


FORWARDING_USER = CallForwardingDefinition(
    name="Buzz Lightyear", extension="1001", forwarding_number="15555550100"
)


def test_prompt_select_call_forwarding_definition(
    fake_questionary: FakeQuestionary, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify each roster user is offered and the chosen one is returned."""
    monkeypatch.setattr(
        prompts, "load_call_forwarding_users", lambda: [FORWARDING_USER]
    )
    fake_questionary.select.return_value.ask.return_value = FORWARDING_USER

    assert prompt_select_call_forwarding_definition() == FORWARDING_USER
    choices = fake_questionary.select.call_args.kwargs["choices"]
    assert [choice.title for choice in choices] == ["Buzz Lightyear (1001)"]


def test_prompt_select_call_forwarding_definition_no_users(
    fake_questionary: FakeQuestionary, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify an empty roster is reported before any prompt is shown."""
    monkeypatch.setattr(prompts, "load_call_forwarding_users", list)

    with pytest.raises(AsteriskCliError, match="No call forwarding users"):
        prompt_select_call_forwarding_definition()

    fake_questionary.select.assert_not_called()
