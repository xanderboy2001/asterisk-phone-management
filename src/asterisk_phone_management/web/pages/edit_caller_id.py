"""Edit caller ID page component."""

from typing import Literal

from nicegui import ui

from asterisk_phone_management.core.constants import CALLERID_DIRECTIVE
from asterisk_phone_management.core.exceptions import (
    AsteriskCliError,
    FileTransactionError,
)
from asterisk_phone_management.core.theme import DRACULA
from asterisk_phone_management.core.validators import (
    validate_caller_id,
    validate_extension,
)
from asterisk_phone_management.schemas.models import ConfigMatch
from asterisk_phone_management.services.caller_id import edit_caller_id
from asterisk_phone_management.services.device_actions import SIP_MODULE
from asterisk_phone_management.services.search import search_for_extension
from asterisk_phone_management.web.utils import theme
from asterisk_phone_management.web.utils.dialogs import confirm
from asterisk_phone_management.web.utils.errors import report_unexpected_error
from asterisk_phone_management.web.utils.inputs import (
    caller_id_input,
    extension_input,
)
from asterisk_phone_management.web.utils.reload import reload_after_change
from asterisk_phone_management.web.utils.styles import (
    BUTTON_CLASSES,
    BUTTON_PROPS,
    ERROR_TEXT_CLASSES,
    HEADING_CLASSES,
    RESULT_CARD_CLASSES,
    RESULTS_CONTAINER_CLASSES,
)


def _save_caller_id(
    extension: str,
    new_caller_id: str,
    selected_matches: list[ConfigMatch],
    entries: str,
) -> bool:
    """Save selected caller ID changes and report the result to the user.

    Args:
        extension: The extension whose caller ID is being changed.
        new_caller_id: The caller ID value to save.
        selected_matches: Configuration lines selected for update.
        entries: Singular or plural label used in the success message.

    Returns:
        True if the update succeeds, False if it fails.
    """
    count = len(selected_matches)
    try:
        edit_caller_id(selected_matches, new_caller_id)
    except (AsteriskCliError, FileTransactionError) as e:
        ui.notify(
            f"Failed to set caller ID for extension {extension} "
            f"to '{new_caller_id}': {e!s}",
            type="negative",
            multi_line=True,
            textColor="dark",
        )
        return False
    except Exception:  # ruff: ignore[catch-exception-or-base-exception] - last-resort handler
        report_unexpected_error(f"set the caller ID for extension {extension}")
        return False

    ui.notify(
        f"Successfully set caller ID of {count} {entries} "
        f"for extension {extension} to '{new_caller_id}'.",
        type="positive",
        textColor="dark",
    )
    return True


async def on_submit(
    extension: str | None,
    new_caller_id: str | None,
    selected_matches: list[ConfigMatch],
) -> None:
    """Handle submission of caller ID edit request.

    Args:
        extension: The target extension.
        new_caller_id: The new caller ID value.
        selected_matches: The ConfigMatch entries selected for update.
    """
    extension: str = (extension or "").strip()
    new_caller_id: str = (new_caller_id or "").strip()
    if not extension:
        ui.notify("No extension!", type="negative", textColor="dark")
        return

    if not new_caller_id:
        ui.notify("No caller ID!", type="negative", textColor="dark")
        return

    for validation_result in (
        validate_extension(extension),
        validate_caller_id(new_caller_id),
    ):
        if validation_result is not True:
            ui.notify(
                str(validation_result), type="negative", textColor="dark"
            )
            return

    if not selected_matches:
        ui.notify("No entries selected!", type="warning", textColor="dark")
        return

    count: int = len(selected_matches)
    entries: Literal["entry", "entries"] = "entry" if count == 1 else "entries"

    confirmation_msg = (
        f"Are you sure you want to set the caller ID of {count} "
        f"{entries} for extension {extension} "
        f"to '{new_caller_id}'?"
    )
    confirmed = await confirm(confirmation_msg)
    if confirmed and _save_caller_id(
        extension, new_caller_id, selected_matches, entries
    ):
        reload_after_change(SIP_MODULE)


def _caller_id_matches(extension: str) -> list[ConfigMatch]:
    """Return caller ID matches for an extension.

    Args:
        extension: The extension to search for.

    Returns:
        The ``callerid=`` lines found for the extension.
    """
    return [
        match
        for match in search_for_extension(extension)
        if match.matched_text.startswith(CALLERID_DIRECTIVE)
    ]


def _get_selected_matches(
    matches: list[ConfigMatch],
    selected_flags: list[bool],
) -> list[ConfigMatch]:
    """Return the caller ID matches selected by the user.

    Args:
        matches: Caller ID configuration matches.
        selected_flags: Selection state corresponding to each match.

    Returns:
        The selected configuration matches.
    """
    return [
        match
        for match, selected in zip(matches, selected_flags, strict=True)
        if selected
    ]


def _edit_caller_id_page() -> None:
    """Render the edit caller ID page.

    All search state lives inside this function, so every browser
    visit gets its own results and selections.
    """
    current_matches: list[ConfigMatch] = []
    selected_flags: list[bool] = []
    # The extension the current results belong to. Updates use this,
    # not the input box, so editing the box after a search can't
    # point the update at a different extension.
    searched: dict[str, str] = {"extension": ""}

    def _set_selected(index: int, *, checked: bool) -> None:
        """Record the selected state for one caller ID match."""
        selected_flags[index] = checked

    @ui.refreshable
    def results_view() -> None:
        """Render the current matches as selectable cards."""
        if not current_matches:
            ui.label("No matches found.").classes(ERROR_TEXT_CLASSES)
            return

        for idx, match in enumerate(current_matches):
            with (
                ui.card().classes(RESULT_CARD_CLASSES),
                ui.row().classes("items-center gap-2 w-full"),
            ):
                ui.checkbox(
                    value=True,
                    on_change=lambda e, i=idx: _set_selected(
                        index=i, checked=bool(e.value)
                    ),
                ).mark(f"select-{idx}")
                with ui.column().classes("flex-grow"):
                    ui.label(
                        f"{match.file_path.name}:{match.line_number}"
                    ).classes(f"font-bold text-[{DRACULA.cyan}]")
                    ui.label(match.matched_text).classes(
                        f"text-sm text-[{DRACULA.foreground}]"
                        " font-mono overflow-x-auto"
                        " whitespace-nowrap block max-w-full pb-1"
                    )

    async def _submit(new_caller_id: str | None) -> None:
        """Submit the current caller ID selection for update."""
        await on_submit(
            searched["extension"],
            new_caller_id,
            _get_selected_matches(current_matches, selected_flags),
        )

    def _show_update_area() -> None:
        """Render update controls when caller ID matches are available."""
        update_area.clear()
        if not current_matches:
            return

        with (
            update_area,
            ui.row().classes("w-full items-center justify-center gap-2 mt-4"),
        ):
            cid_input = caller_id_input()
            ui.button(
                text="Update Selected",
                on_click=lambda: _submit(cid_input.value),
            ).props(BUTTON_PROPS).classes(BUTTON_CLASSES)
            cid_input.on("keydown.enter", lambda: _submit(cid_input.value))

    def _search(ext: str | None) -> None:
        """Search for caller ID entries and refresh the page state."""
        ext = (ext or "").strip()
        if not ext:
            ui.notify(
                "Please enter an extension.",
                type="warning",
                textColor="dark",
            )
            return

        current_matches[:] = _caller_id_matches(ext)
        selected_flags[:] = [True] * len(current_matches)
        searched["extension"] = ext
        results_view.refresh()
        _show_update_area()

    with theme.frame("Edit Caller ID"):
        ui.label("Edit Caller ID").classes(HEADING_CLASSES)

        with ui.row().classes(
            "w-full max-w-2xl mx-auto items-center justify-center gap-2"
        ):
            ext_input = extension_input()
            ext_input.on("keydown.enter", lambda: _search(ext_input.value))
            ui.button(
                text="Search", on_click=lambda: _search(ext_input.value)
            ).props(BUTTON_PROPS).classes(BUTTON_CLASSES).mark("search-button")

        with ui.column().classes(RESULTS_CONTAINER_CLASSES):
            results_view()

        update_area = ui.column().classes(
            "w-full max-w-2xl mx-auto items-center justify-center"
        )
        _show_update_area()


def register_page() -> None:
    """Register the edit caller ID page route with NiceGUI."""
    ui.page("/edit-caller-id")(_edit_caller_id_page)
