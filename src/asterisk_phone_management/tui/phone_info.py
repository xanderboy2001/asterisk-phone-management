"""Get information about the Asterisk System and the phones in it."""

import re

from asterisk_phone_management.core.settings import get_settings
from asterisk_phone_management.schemas import Phone
from asterisk_phone_management.services.search import map_devices_to_extensions

PHONE_HEADER_RE = re.compile(r"\[(?P<mac>S[EI]P[0-9A-Fa-f]{12})\]\(phone\)")


def get_phones_list() -> list[Phone]:
    """Get the phones defined in the SIP configuration.

    Returns:
        One phone for each section that uses the phone template, with
        extension 'None' if no dial line references it.
    """
    caller_ids: dict[str, str] = {}
    device = None

    for line_raw in get_settings().sip_conf.read_text().splitlines():
        line = line_raw.strip()

        if line.startswith("["):
            header = PHONE_HEADER_RE.match(line)
            device = header["mac"].upper() if header else None
            if device is not None:
                caller_ids[device] = ""
        elif device is not None and line.startswith("callerid="):
            caller_ids[device] = line.removeprefix("callerid=")

    extensions = map_devices_to_extensions()

    return [
        Phone(
            extension=extensions.get(device, "None"),
            mac_address=device.removeprefix("SEP").removeprefix("SIP"),
            caller_id=caller_id,
        )
        for device, caller_id in caller_ids.items()
    ]
