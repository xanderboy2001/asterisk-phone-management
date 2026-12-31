"""Phone reboot page component."""

from nicegui import ui

from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
    DeviceCommunicationError,
    RebootUnconfirmedError,
)
from asterisk_phone_management.core.validators import validate_extension
from asterisk_phone_management.services.device_actions import reboot_phone
from asterisk_phone_management.web.utils import theme
from asterisk_phone_management.web.utils.dialogs import confirm
from asterisk_phone_management.web.utils.errors import report_unexpected_error
from asterisk_phone_management.web.utils.inputs import extension_input
from asterisk_phone_management.web.utils.styles import (
    BUTTON_CLASSES,
    BUTTON_PROPS,
    HEADING_CLASSES,
)


async def on_submit(extension: str | None) -> None:
    """Handle submission of phone reboot request.

    Args:
        extension: The target phone extension to reboot.
    """
    extension = (extension or "").strip()
    if not extension:
        ui.notify("No data!", type="negative", textColor="dark")
        return

    validation_result = validate_extension(extension)
    if validation_result is not True:
        ui.notify(str(validation_result), type="negative", textColor="dark")
        return

    confirmed = await confirm(
        f"Are you sure you want to reboot extension {extension}?"
    )

    if confirmed:
        try:
            ui.notify(
                f"Attempting to reboot {extension}...",
                type="info",
                textColor="dark",
            )
            reboot_phone(extension)
            ui.notify(
                f"Successfully sent reboot command to {extension}.",
                type="positive",
            )
        except RebootUnconfirmedError as e:
            ui.notify(
                f"Couldn't confirm that {extension} rebooted: {e!s}",
                type="warning",
                multi_line=True,
                textColor="dark",
            )
        except DeviceCommunicationError as e:
            ui.notify(
                f"Failed to reboot {extension}: {e!s}",
                type="negative",
                multi_line=True,
                textColor="dark",
            )
        except AsteriskCliError as e:
            ui.notify(
                f"Failed to reboot {extension}: {e!s}",
                type="negative",
                multi_line=True,
                textColor="dark",
            )
        except Exception:  # ruff: ignore[catch-exception-or-base-exception] - last-resort handler
            report_unexpected_error(f"reboot {extension}")


def register_page() -> None:
    """Register the reboot phone page route with NiceGUI."""

    @ui.page("/reboot-phone")
    def reboot_phone_page() -> None:
        """Render the reboot phone page."""
        with theme.frame("Reboot Phone"):
            ui.label("Reboot a Phone").classes(HEADING_CLASSES)

            with ui.row().classes(
                "w-full max-w-2xl mx-auto items-center justify-center gap-2"
            ):
                input_obj = extension_input()
                input_obj.on(
                    "keydown.enter", lambda: on_submit(input_obj.value)
                )
                ui.button(
                    text="Submit", on_click=lambda: on_submit(input_obj.value)
                ).classes(BUTTON_CLASSES).props(BUTTON_PROPS)
