"""Tests for the shared confirmation dialog."""

import pytest
from nicegui import ui
from nicegui.testing import User

from asterisk_phone_management.web.utils.dialogs import confirm


@pytest.fixture
def dialog_page(user: User) -> list[bool]:
    """Register a scratch page whose button opens a dialog with detail text.

    Returns:
        The answers the dialog returned, in order.
    """
    del user  # Only needed so the app is loaded first.
    answers: list[bool] = []

    @ui.page("/__test_dialogs")
    def _dialogs_test_page() -> None:
        """Scratch page that opens a confirm dialog without a detail mark."""

        async def _ask() -> None:
            """Open the dialog, record the answer, and announce it."""
            answer = await confirm("Proceed?", detail="Extra detail")
            answers.append(answer)
            ui.notify(f"Answer: {answer}")

        ui.button("Go", on_click=_ask)

    return answers


@pytest.mark.parametrize(
    ("marker", "expected"), [("confirm-yes", True), ("confirm-no", False)]
)
async def test_confirm_shows_unmarked_detail(
    user: User, dialog_page: list[bool], marker: str, expected: bool
) -> None:
    """Verify detail text is shown without a marker and the answer returned."""
    await user.open("/__test_dialogs")
    user.find("Go").click()

    await user.should_see("Proceed?")
    await user.should_see("Extra detail")
    user.find(marker=marker).click()
    await user.should_see(f"Answer: {expected}")

    assert dialog_page == [expected]
