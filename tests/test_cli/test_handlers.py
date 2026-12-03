"""Unit tests for CLI user command handlers."""

import logging
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from asterisk_phone_management.cli import handlers
from asterisk_phone_management.cli.handlers import (
    handle_edit_caller_id,
    handle_reboot_phone,
    handle_register_phone,
    handle_remove_phone,
    handle_replace_phone,
    handle_reset_vm_password,
    handle_search_for_caller_id,
    handle_search_for_extension,
    handle_search_for_mac_address,
    handle_toggle_call_forwarding,
)
from asterisk_phone_management.core.constants import CallForwardingDefinition
from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.schemas.models import (
    ConfigMatch,
    Phone,
    Voicemail,
)


def test_handle_search_for_extension(mocker: MockerFixture) -> None:
    """Verify handle search for extension."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_extension",
        return_value="1001",
    )
    mock_search = mocker.patch(
        "asterisk_phone_management.cli.handlers.search_for_extension"
    )

    handle_search_for_extension()

    mock_search.assert_called_once_with("1001")


def test_handle_search_for_mac_address(mocker: MockerFixture) -> None:
    """Verify handle search for mac address."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_mac_addr",
        return_value="AABBCCDDEEFF",
    )
    mock_search = mocker.patch(
        "asterisk_phone_management.cli.handlers.search_for_mac_address"
    )

    handle_search_for_mac_address()

    mock_search.assert_called_once_with("AABBCCDDEEFF")


def test_handle_search_for_caller_id(mocker: MockerFixture) -> None:
    """Verify handle search for caller id."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_search_query",
        return_value="John",
    )
    mock_search = mocker.patch(
        "asterisk_phone_management.cli.handlers.search_for_caller_id"
    )

    handle_search_for_caller_id()

    mock_search.assert_called_once_with("John")


HANDLERS = "asterisk_phone_management.cli.handlers"
PHONE = Phone(
    extension="1001", mac_address="AABBCCDDEEFF", caller_id='"John" <1001>'
)


@pytest.fixture
def mock_confirm(patch_module: Callable[..., None]) -> MagicMock:
    """Replace ``questionary.confirm`` as seen by handlers.py only.

    Returns:
        The mock that stands in for ``questionary.confirm``.
    """
    confirm = MagicMock()
    patch_module(handlers, "questionary", confirm=confirm)
    return confirm


@pytest.fixture
def register_inputs(mocker: MockerFixture) -> None:
    """Answer the register prompts and hide the summary table."""
    mocker.patch(f"{HANDLERS}.read_extension", return_value="1001")
    mocker.patch(f"{HANDLERS}.read_mac_addr", return_value="AABBCCDDEEFF")
    mocker.patch(f"{HANDLERS}.read_caller_id", return_value='"John" <1001>')
    mocker.patch(f"{HANDLERS}.print_phone_table")


@pytest.mark.usefixtures("register_inputs")
def test_handle_register_phone_without_voicemail(
    mocker: MockerFixture,
) -> None:
    """Verify handle register phone without voicemail."""
    mocker.patch(f"{HANDLERS}.prompt_use_voicemail", return_value=False)
    mocker.patch(f"{HANDLERS}.ask", return_value=True)
    mock_register = mocker.patch(f"{HANDLERS}.register_phone")

    handle_register_phone()

    mock_register.assert_called_once_with(PHONE, None)


@pytest.mark.usefixtures("register_inputs")
def test_handle_register_phone_with_voicemail(mocker: MockerFixture) -> None:
    """Verify handle register phone with voicemail."""
    mocker.patch(f"{HANDLERS}.prompt_use_voicemail", return_value=True)
    mocker.patch(f"{HANDLERS}.read_name", return_value="John Doe")
    mocker.patch(f"{HANDLERS}.read_email", return_value="john@example.com")
    mocker.patch(f"{HANDLERS}.ask", return_value=True)
    mock_register = mocker.patch(f"{HANDLERS}.register_phone")

    handle_register_phone()

    mock_register.assert_called_once_with(
        PHONE, Voicemail(name="John Doe", email="john@example.com")
    )


@pytest.mark.usefixtures("register_inputs")
def test_handle_register_phone_declined(mocker: MockerFixture) -> None:
    """Answering No at the confirmation registers nothing."""
    mocker.patch(f"{HANDLERS}.prompt_use_voicemail", return_value=False)
    mocker.patch(f"{HANDLERS}.ask", return_value=False)
    mock_register = mocker.patch(f"{HANDLERS}.register_phone")

    handle_register_phone()

    mock_register.assert_not_called()


@pytest.mark.usefixtures("register_inputs")
def test_handle_register_phone_ctrl_c(
    mocker: MockerFixture, mock_confirm: MagicMock
) -> None:
    """Ctrl+C at the confirmation cancels without registering."""
    mocker.patch(f"{HANDLERS}.prompt_use_voicemail", return_value=False)
    mock_confirm.return_value.ask.return_value = None
    mock_register = mocker.patch(f"{HANDLERS}.register_phone")

    with pytest.raises(KeyboardInterrupt):
        handle_register_phone()

    mock_register.assert_not_called()


@pytest.fixture
def found_phone(mocker: MockerFixture) -> MagicMock:
    """Resolve any search to PHONE and hide the summary table.

    Returns:
        The mock standing in for ``resolve_phone``.
    """
    mocker.patch(f"{HANDLERS}.print_phone_table")
    mock = MagicMock(return_value=PHONE)
    mocker.patch(f"{HANDLERS}.resolve_phone", mock)
    return mock


@pytest.mark.parametrize(
    ("method", "reader", "key"),
    [
        ("ext", "read_extension", "1001"),
        ("mac", "read_mac_addr", "AABBCCDDEEFF"),
    ],
)
def test_handle_remove_phone(
    mocker: MockerFixture,
    found_phone: MagicMock,
    method: str,
    reader: str,
    key: str,
) -> None:
    """Verify the phone is looked up, confirmed, then removed."""
    mocker.patch(f"{HANDLERS}.prompt_search_method", return_value=method)
    mocker.patch(f"{HANDLERS}.{reader}", return_value=key)
    mocker.patch(f"{HANDLERS}.ask", return_value=True)
    mock_remove = mocker.patch(f"{HANDLERS}.remove_phone")

    handle_remove_phone()

    found_phone.assert_called_once_with(method, key)
    mock_remove.assert_called_once_with(PHONE)


@pytest.mark.usefixtures("found_phone")
def test_handle_remove_phone_declined(mocker: MockerFixture) -> None:
    """Answering No removes nothing."""
    mocker.patch(f"{HANDLERS}.prompt_search_method", return_value="ext")
    mocker.patch(f"{HANDLERS}.read_extension", return_value="1001")
    mocker.patch(f"{HANDLERS}.ask", return_value=False)
    mock_remove = mocker.patch(f"{HANDLERS}.remove_phone")

    handle_remove_phone()

    mock_remove.assert_not_called()


def test_handle_remove_phone_not_found(mocker: MockerFixture) -> None:
    """Verify a failed lookup stops before the confirmation prompt."""
    mocker.patch(f"{HANDLERS}.prompt_search_method", return_value="ext")
    mocker.patch(f"{HANDLERS}.read_extension", return_value="9999")
    mocker.patch(
        f"{HANDLERS}.resolve_phone",
        side_effect=AsteriskCliError("Could not find phone"),
    )
    mock_ask = mocker.patch(f"{HANDLERS}.ask")
    mock_remove = mocker.patch(f"{HANDLERS}.remove_phone")

    with pytest.raises(AsteriskCliError, match="Could not find phone"):
        handle_remove_phone()

    mock_ask.assert_not_called()
    mock_remove.assert_not_called()


@pytest.mark.parametrize(
    ("method", "reader", "key"),
    [
        ("ext", "read_extension", "1001"),
        ("mac", "read_mac_addr", "AABBCCDDEEFF"),
    ],
)
def test_handle_replace_phone(
    mocker: MockerFixture,
    found_phone: MagicMock,
    method: str,
    reader: str,
    key: str,
) -> None:
    """Verify the phone is looked up, the new MAC read and confirmed, then swapped."""
    mocker.patch(f"{HANDLERS}.prompt_search_method", return_value=method)
    mocker.patch(f"{HANDLERS}.read_extension", return_value="1001")
    mocker.patch(
        f"{HANDLERS}.read_mac_addr",
        side_effect=[key, "112233445566"]
        if reader == "read_mac_addr"
        else ["112233445566"],
    )
    mocker.patch(f"{HANDLERS}.ask", return_value=True)
    mock_replace = mocker.patch(f"{HANDLERS}.replace_phone")

    handle_replace_phone()

    found_phone.assert_called_once_with(method, key)
    mock_replace.assert_called_once_with(PHONE, "112233445566")


@pytest.mark.usefixtures("found_phone")
def test_handle_replace_phone_declined(mocker: MockerFixture) -> None:
    """Answering No replaces nothing."""
    mocker.patch(f"{HANDLERS}.prompt_search_method", return_value="ext")
    mocker.patch(f"{HANDLERS}.read_extension", return_value="1001")
    mocker.patch(f"{HANDLERS}.read_mac_addr", return_value="112233445566")
    mocker.patch(f"{HANDLERS}.ask", return_value=False)
    mock_replace = mocker.patch(f"{HANDLERS}.replace_phone")

    handle_replace_phone()

    mock_replace.assert_not_called()


def test_handle_reset_vm_password(mocker: MockerFixture) -> None:
    """Verify handle reset vm password."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_extension",
        return_value="1001",
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_new_password",
        return_value="5678",
    )
    mock_reset = mocker.patch(
        "asterisk_phone_management.cli.handlers.reset_vm_password"
    )

    handle_reset_vm_password()

    mock_reset.assert_called_once_with("1001", "5678")


def test_handle_reboot_phone(mocker: MockerFixture) -> None:
    """Verify handle reboot phone."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_extension",
        return_value="1001",
    )
    mock_reboot = mocker.patch(
        "asterisk_phone_management.cli.handlers.reboot_phone"
    )

    handle_reboot_phone()

    mock_reboot.assert_called_once_with("1001")


def test_handle_edit_caller_id_single_match(mocker: MockerFixture) -> None:
    """Test handle_edit_caller_id with a single caller ID match."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_extension",
        return_value="1001",
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_caller_id",
        return_value='"New Name" <1001>',
    )
    mock_search = mocker.patch(
        "asterisk_phone_management.cli.handlers.search_for_extension",
        return_value=[
            ConfigMatch(
                file_path=Path("sip.conf"),
                line_number=5,
                matched_text='callerid="Old Name" <1001>',
            )
        ],
    )
    mock_edit = mocker.patch(
        "asterisk_phone_management.cli.handlers.edit_caller_id"
    )

    handle_edit_caller_id()

    mock_edit.assert_called_once_with(
        mock_search.return_value, '"New Name" <1001>'
    )


def test_handle_edit_caller_id_no_extension_matches(
    mocker: MockerFixture,
) -> None:
    """Test handle_edit_caller_id raises when no extension matches found."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_extension",
        return_value="9999",
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_caller_id",
        return_value='"New Name" <9999>',
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.search_for_extension",
        return_value=[],
    )

    with pytest.raises(AsteriskCliError, match="No matches found for 9999"):
        handle_edit_caller_id()


def test_handle_edit_caller_id_no_caller_id_matches(
    mocker: MockerFixture,
) -> None:
    """Test handle_edit_caller_id raises when no caller ID directive found."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_extension",
        return_value="1001",
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_caller_id",
        return_value='"New Name" <1001>',
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.search_for_extension",
        return_value=[
            ConfigMatch(
                file_path=Path("extensions.conf"),
                line_number=5,
                matched_text="some other content",
            )
        ],
    )

    with pytest.raises(AsteriskCliError, match="No caller ID"):
        handle_edit_caller_id()


def test_handle_edit_caller_id_multiple_matches_prompts(
    mocker: MockerFixture,
) -> None:
    """Test handle_edit_caller_id with multiple caller ID matches prompts user."""
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_extension",
        return_value="1001",
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.read_caller_id",
        return_value='"New Name" <1001>',
    )
    mocker.patch(
        "asterisk_phone_management.cli.handlers.search_for_extension",
        return_value=[
            ConfigMatch(
                file_path=Path("sip.conf"),
                line_number=5,
                matched_text='callerid="Old Name 1" <1001>',
            ),
            ConfigMatch(
                file_path=Path("sip.conf"),
                line_number=10,
                matched_text='callerid="Old Name 2" <1001>',
            ),
        ],
    )
    mock_prompt = mocker.patch(
        "asterisk_phone_management.cli.handlers.prompt_select_caller_id",
    )
    mock_edit = mocker.patch(
        "asterisk_phone_management.cli.handlers.edit_caller_id"
    )

    handle_edit_caller_id()

    matches = mock_prompt.call_args.args[0]
    assert [m.line_number for m in matches] == [5, 10]
    mock_edit.assert_called_once_with(
        mock_prompt.return_value, '"New Name" <1001>'
    )


FORWARDING_USER = CallForwardingDefinition(
    name="Buzz Lightyear", extension="1001", forwarding_number="15555550100"
)


@pytest.fixture
def forwarding_user(mocker: MockerFixture) -> None:
    """Pick the test user at the roster prompt."""
    mocker.patch(
        f"{HANDLERS}.prompt_select_call_forwarding_definition",
        return_value=FORWARDING_USER,
    )


@pytest.mark.usefixtures("forwarding_user")
@pytest.mark.parametrize(
    ("enabled", "action"), [(True, "disable"), (False, "enable")]
)
def test_handle_toggle_call_forwarding(
    mocker: MockerFixture,
    mock_confirm: MagicMock,
    caplog: pytest.LogCaptureFixture,
    enabled: bool,
    action: str,
) -> None:
    """Verify confirming toggles in the right direction without debug noise."""
    mocker.patch(f"{HANDLERS}.forwarding_enabled", return_value=enabled)
    mock_confirm.return_value.ask.return_value = True
    mock_toggle = mocker.patch(
        f"{HANDLERS}.toggle_call_forwarding", autospec=True
    )

    with caplog.at_level(logging.DEBUG):
        handle_toggle_call_forwarding()

    mock_toggle.assert_called_once_with(FORWARDING_USER, action)
    messages = {record.getMessage() for record in caplog.records}
    assert not messages & {"True", "False"}


@pytest.mark.usefixtures("forwarding_user")
def test_handle_toggle_call_forwarding_declined(
    mocker: MockerFixture, mock_confirm: MagicMock
) -> None:
    """Answering No changes nothing."""
    mocker.patch(f"{HANDLERS}.forwarding_enabled", return_value=False)
    mock_confirm.return_value.ask.return_value = False
    mock_toggle = mocker.patch(f"{HANDLERS}.toggle_call_forwarding")

    handle_toggle_call_forwarding()

    mock_toggle.assert_not_called()


@pytest.mark.parametrize(
    "handler", [handle_remove_phone, handle_replace_phone]
)
def test_unknown_search_method_does_nothing(
    mocker: MockerFixture, handler: Callable[[], None]
) -> None:
    """Verify a search method without a key reader stops before any lookup."""
    mocker.patch(f"{HANDLERS}.prompt_search_method", return_value="callerid")
    mock_resolve = mocker.patch(f"{HANDLERS}.resolve_phone")

    handler()

    mock_resolve.assert_not_called()
