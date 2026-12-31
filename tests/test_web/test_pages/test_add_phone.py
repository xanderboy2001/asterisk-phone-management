"""Tests for the add phone page."""

from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User

from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.schemas import Phone, Voicemail
from asterisk_phone_management.web.pages import add_phone

add_phone.register_page()


@pytest.fixture
def mock_register(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(add_phone, "register_phone", mock)
    return mock


async def _fill_form(user: User) -> None:
    await user.open("/add-phone")
    user.find("Enter a MAC Address").type("AABBCCDDEEFF")
    user.find("Enter an Extension").type("1234")
    user.find("Enter a Caller ID").type("John Smith")


def _use_voicemail(user: User) -> None:
    next(iter(user.find(ui.radio).elements)).value = "Yes"


async def test_add_phone_without_voicemail(
    user: User, mock_register: MagicMock, mock_reload: MagicMock
) -> None:
    await _fill_form(user)
    user.find(kind=ui.button, content="Add Phone").click()
    await user.should_see("Register extension 1234?")
    user.find(marker="confirm-yes").click()
    await user.should_see("Successfully registered extension 1234.")
    mock_register.assert_called_once_with(
        Phone(
            extension="1234",
            mac_address="AABBCCDDEEFF",
            caller_id="John Smith <1234>",
        ),
        None,
    )
    assert mock_reload.call_count == 2


async def test_add_phone_with_autofilled_voicemail(
    user: User, mock_register: MagicMock, mock_reload: MagicMock
) -> None:
    await _fill_form(user)
    _use_voicemail(user)
    user.find(kind=ui.button, content="Add Phone").click()
    await user.should_see("Register extension 1234?")
    user.find(marker="confirm-yes").click()
    await user.should_see("Successfully registered extension 1234.")
    assert mock_register.call_args.args[1] == Voicemail(
        name="John Smith", email="john.smith@cabvi.org"
    )
    assert mock_reload.call_count == 3


async def test_add_phone_cancel_does_not_register(
    user: User, mock_register: MagicMock
) -> None:
    await _fill_form(user)
    user.find(kind=ui.button, content="Add Phone").click()
    await user.should_see("Register extension 1234?")
    user.find(marker="confirm-no").click()
    await user.should_not_see("Successfully registered")
    mock_register.assert_not_called()


async def test_add_phone_invalid_input_is_rejected(
    user: User, mock_register: MagicMock
) -> None:
    await user.open("/add-phone")
    user.find(kind=ui.button, content="Add Phone").click()
    await user.should_not_see("Successfully registered")
    mock_register.assert_not_called()


async def test_add_phone_voicemail_requires_name_and_email(
    user: User, mock_register: MagicMock
) -> None:
    await user.open("/add-phone")
    user.find("Enter a MAC Address").type("AABBCCDDEEFF")
    user.find("Enter an Extension").type("1234")
    _use_voicemail(user)
    user.find(kind=ui.button, content="Add Phone").click()
    await user.should_see("Voicemail name and email are required.")
    mock_register.assert_not_called()


async def test_add_phone_cli_error(
    user: User, mock_register: MagicMock, mock_reload: MagicMock
) -> None:
    mock_register.side_effect = AsteriskCliError("boom")
    await _fill_form(user)
    user.find(kind=ui.button, content="Add Phone").click()
    await user.should_see("Register extension 1234?")
    user.find(marker="confirm-yes").click()
    await user.should_see("Failed to register extension 1234: boom")
    mock_reload.assert_not_called()


@pytest.mark.usefixtures("expect_error_log")
async def test_add_phone_unexpected_error(
    user: User, mock_register: MagicMock
) -> None:
    mock_register.side_effect = RuntimeError("bug")
    await _fill_form(user)
    user.find(kind=ui.button, content="Add Phone").click()
    await user.should_see("Register extension 1234?")
    user.find(marker="confirm-yes").click()
    await user.should_see("Couldn't register extension 1234: unexpected error")
