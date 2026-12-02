"""Tests for the reboot phone page."""

from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User

from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
    DeviceCommunicationError,
    RebootUnconfirmedError,
)
from asterisk_phone_management.web.pages import reboot_phone as reboot_page

reboot_page.register_page()


async def test_reboot_page_shows_heading_and_input(user: User) -> None:
    """Verify the reboot page renders its heading and extension input."""
    await user.open("/reboot-phone")
    await user.should_see("Reboot a Phone")
    await user.should_see("Enter an Extension")


async def test_reboot_submit_with_no_value_warns(user: User) -> None:
    """Verify submitting without an extension shows a 'No data!' notification."""
    await user.open("/reboot-phone")
    user.find("Submit").click()
    await user.should_see("No data!")


async def test_reboot_confirm_success(
    user: User, monkeypatch: pytest.MonkeyPatch, mock_reload: MagicMock
) -> None:
    """Verify confirming reboots the phone; no config changed, so no reload."""
    mock_reboot = MagicMock()
    monkeypatch.setattr(reboot_page, "reboot_phone", mock_reboot)
    await user.open("/reboot-phone")
    user.find("Enter an Extension").type("1234")
    user.find("Submit").click()
    await user.should_see("Are you sure you want to reboot extension 1234?")
    with user.scope(ui.dialog):
        user.find(marker="confirm-yes").click()
    await user.should_see("Successfully sent reboot command to 1234.")
    mock_reboot.assert_called_once_with("1234")
    mock_reload.assert_not_called()


async def test_reboot_cancel_does_not_reboot(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify cancelling the confirmation dialog does not call reboot_phone."""
    mock_reboot = MagicMock()
    monkeypatch.setattr(reboot_page, "reboot_phone", mock_reboot)
    await user.open("/reboot-phone")
    user.find("Enter an Extension").type("1234")
    user.find("Submit").click()
    await user.should_see("Are you sure you want to reboot extension 1234?")
    with user.scope(ui.dialog):
        user.find(marker="confirm-no").click()
    mock_reboot.assert_not_called()


async def test_reboot_device_communication_error(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a DeviceCommunicationError is reported via a negative toast."""
    monkeypatch.setattr(
        reboot_page,
        "reboot_phone",
        MagicMock(side_effect=DeviceCommunicationError("SSH timed out")),
    )
    await user.open("/reboot-phone")
    user.find("Enter an Extension").type("1234")
    user.find("Submit").click()
    await user.should_see("Are you sure you want to reboot extension 1234?")
    with user.scope(ui.dialog):
        user.find(marker="confirm-yes").click()
    await user.should_see("Failed to reboot 1234: SSH timed out")


async def test_reboot_unconfirmed_is_reported(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a reboot the phone didn't confirm is a warning, not a success."""
    monkeypatch.setattr(
        reboot_page,
        "reboot_phone",
        MagicMock(
            side_effect=RebootUnconfirmedError(
                "Sent reboot to 192.168.1.50, but the phone didn't disconnect "
                "within 5s. Check whether it restarted."
            )
        ),
    )
    await user.open("/reboot-phone")
    user.find("Enter an Extension").type("1234")
    user.find("Submit").click()
    await user.should_see("Are you sure you want to reboot extension 1234?")
    with user.scope(ui.dialog):
        user.find(marker="confirm-yes").click()
    await user.should_see("Couldn't confirm that 1234 rebooted")
    await user.should_see("didn't disconnect within 5s")
    await user.should_not_see("Successfully sent reboot command")


async def test_reboot_generic_cli_error(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a generic AsteriskCliError is reported via a negative toast."""
    monkeypatch.setattr(
        reboot_page,
        "reboot_phone",
        MagicMock(side_effect=AsteriskCliError("boom")),
    )
    await user.open("/reboot-phone")
    user.find("Enter an Extension").type("1234")
    user.find("Submit").click()
    await user.should_see("Are you sure you want to reboot extension 1234?")
    with user.scope(ui.dialog):
        user.find(marker="confirm-yes").click()
    await user.should_see("Failed to reboot 1234: boom")


async def test_reboot_phone_invalid_extension_is_rejected(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a partial extension is rejected before the confirm dialog opens."""
    mock_service = MagicMock()
    monkeypatch.setattr(reboot_page, "reboot_phone", mock_service)
    await user.open("/reboot-phone")
    user.find("Enter an Extension").type("1")
    user.find("Submit").click()
    await user.should_see("Extension must be 4 digits.")
    await user.should_not_see(marker="confirm-yes")
    mock_service.assert_not_called()


@pytest.mark.usefixtures("expect_error_log")
async def test_reboot_unexpected_error_is_reported(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify an unexpected error shows a generic message, not a silent failure."""
    monkeypatch.setattr(
        reboot_page, "reboot_phone", MagicMock(side_effect=RuntimeError("bug"))
    )
    await user.open("/reboot-phone")
    user.find("Enter an Extension").type("1234")
    user.find("Submit").click()
    await user.should_see("Are you sure you want to reboot extension 1234?")
    with user.scope(ui.dialog):
        user.find(marker="confirm-yes").click()
    await user.should_see("Couldn't reboot 1234: unexpected error")
