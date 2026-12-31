"""Add phone page component."""

from nicegui import ui

from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.core.validators import (
    validate_caller_id,
    validate_email,
    validate_extension,
    validate_mac_addr,
    validate_vm_field,
)
from asterisk_phone_management.schemas import Phone, Voicemail
from asterisk_phone_management.services.device_actions import (
    DIALPLAN_MODULE,
    SIP_MODULE,
    VOICEMAIL_MODULE,
)
from asterisk_phone_management.services.provisioning import register_phone
from asterisk_phone_management.web.utils import theme
from asterisk_phone_management.web.utils.dialogs import confirm
from asterisk_phone_management.web.utils.errors import report_unexpected_error
from asterisk_phone_management.web.utils.inputs import (
    caller_id_input,
    extension_input,
    mac_address_input,
    styled_input,
)
from asterisk_phone_management.web.utils.reload import reload_after_change
from asterisk_phone_management.web.utils.styles import (
    BUTTON_CLASSES,
    BUTTON_PROPS,
    HEADING_CLASSES,
)
from asterisk_phone_management.web.utils.to_nicegui_validation import (
    to_nicegui_validation,
)


def _format_caller_id(name: str, extension: str) -> str:
    name = name or f'"{extension}"'
    suffix = f"<{extension}>"
    return name if name.endswith(suffix) else f"{name} {suffix}"


def _validation_error(phone: Phone, voicemail: Voicemail | None) -> str | None:
    results = [
        validate_mac_addr(phone.mac_address),
        validate_extension(phone.extension),
        validate_caller_id(phone.caller_id),
    ]
    if voicemail is not None:
        if not voicemail.name or not voicemail.email:
            return "Voicemail name and email are required."
        results += [
            validate_vm_field(voicemail.name),
            validate_vm_field(voicemail.email),
            validate_email(voicemail.email),
        ]
    return next((str(r) for r in results if r is not True), None)


async def _on_submit(phone: Phone, voicemail: Voicemail | None) -> bool:
    error = _validation_error(phone, voicemail)
    if error is not None:
        ui.notify(error, type="negative", textColor="dark")
        return False

    detail = f"MAC: {phone.mac_address}, caller ID: {phone.caller_id}"
    if voicemail:
        detail += f", voicemail: {voicemail.name} ({voicemail.email})"
        if not await confirm(
            message=f"Register extension {phone.extension}?", detail=detail
        ):
            return False

    try:
        register_phone(phone, voicemail)
    except AsteriskCliError as e:
        ui.notify(
            f"Failed to register extension {phone.extension}: {e!s}",
            type="negative",
            multi_line=True,
            textColor="dark",
        )
        return False
    except Exception:  # ruff: ignore[catch-exception-or-base-exception]
        report_unexpected_error(f"register extension {phone.extension}")
        return False

    ui.notify(
        f"Successfully registered extension {phone.extension}.",
        type="positive",
        textColor="dark",
    )
    reload_after_change(SIP_MODULE)
    reload_after_change(DIALPLAN_MODULE)
    if voicemail:
        reload_after_change(VOICEMAIL_MODULE)
    return True


def _add_phone_page() -> None:
    """Render the add phone page."""
    autofilled: dict[str, str] = {"name": "", "email": ""}

    def autofill_voicemail() -> None:
        """Fill the voicemail fields from the caller ID."""
        name = (cid_input.value or "").strip()
        parts = name.lower().replace("'", "").split()
        email = f"{parts[0]}.{parts[-1]}@cabvi.org" if len(parts) > 1 else ""

        # Only replace values that haven't been edited by hand
        if name_input.value == autofilled["name"]:
            name_input.value = autofilled["name"] = name
        if email_input.value == autofilled["email"]:
            email_input.value = autofilled["email"] = email

    def clear_form() -> None:
        """Reset the form for the next phone."""
        autofilled.update(name="", email="")
        for field in (
            mac_input,
            ext_input,
            cid_input,
            name_input,
            email_input,
        ):
            field.value = ""
        voicemail_radio.value = "No"

    async def submit() -> None:
        """Collect the form values and register the phone."""
        extension = (ext_input.value or "").strip()
        phone = Phone(
            extension=extension,
            mac_address=(mac_input.value or "").strip(),
            caller_id=_format_caller_id(
                (cid_input.value or "").strip(), extension
            ),
        )
        voicemail = (
            Voicemail(
                name=(name_input.value or "").strip(),
                email=(email_input.value or "").strip(),
            )
            if voicemail_radio.value == "Yes"
            else None
        )
        if await _on_submit(phone, voicemail):
            clear_form()

    with theme.frame("Add a Phone"):
        ui.label("Add a Phone").classes(HEADING_CLASSES)

        with ui.column().classes(
            "w-full max-w-2xl mx-auto items-center justify-center gap-2"
        ):
            mac_input = mac_address_input()
            ext_input = extension_input()
            cid_input = caller_id_input()
            ui.label("Use voicemail?")
            voicemail_radio = ui.radio(
                options=["Yes", "No"], value="No"
            ).props("inline")

            with (
                ui.column()
                .classes("items-center gap-2")
                .bind_visibility_from(voicemail_radio, "value", value="Yes")
            ):
                name_input = styled_input(
                    label="Voicemail Name",
                    placeholder="John Smith",
                    validation=lambda v: to_nicegui_validation(
                        validate_vm_field(v)
                    ),
                )
                email_input = styled_input(
                    label="Voicemail Email",
                    placeholder="john.smith@cabvi.org",
                    validation=lambda v: to_nicegui_validation(
                        validate_email(v) if v else True
                    ),
                )

            cid_input.on_value_change(autofill_voicemail)
            ui.button("Add Phone", on_click=submit).classes(
                BUTTON_CLASSES
            ).props(BUTTON_PROPS)


def register_page() -> None:
    """Register the add phone page route with NiceGUI."""
    ui.page("/add-phone")(_add_phone_page)
