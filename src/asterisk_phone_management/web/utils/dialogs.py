"""Reusable dialog utilities for the web interface."""

from nicegui import ui

from asterisk_phone_management.web.utils.styles import (
    BUTTON_CLASSES,
    BUTTON_PROPS_NEGATIVE,
    BUTTON_PROPS_POSITIVE,
)


async def confirm(
    message: str, detail: str | None = None, detail_mark: str | None = None
) -> bool:
    """Ask the user to confirm an action.

    Args:
        message: Confirmation message to display.
        detail: Optional additional information to display below the message.
        detail_mark: Optional marker for locating the detail label in UI tests.

    Returns:
        True when the user confirms, False otherwise.
    """
    with ui.dialog() as dialog, ui.card():
        ui.label(message)

        if detail is not None:
            label = ui.label(detail)

            if detail_mark is not None:
                label.mark(detail_mark)

        with ui.row().classes("w-full justify-end"):
            ui.button(
                "No", on_click=lambda: dialog.submit(result=False)
            ).classes(BUTTON_CLASSES).props(BUTTON_PROPS_NEGATIVE).mark(
                "confirm-no"
            )
            ui.button(
                "Yes", on_click=lambda: dialog.submit(result=True)
            ).classes(BUTTON_CLASSES).props(BUTTON_PROPS_POSITIVE).mark(
                "confirm-yes"
            )
    result = await dialog
    return bool(result)
