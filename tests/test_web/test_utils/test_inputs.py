"""Tests for the styled NiceGUI input factory functions."""

import pytest
from nicegui import ui
from nicegui.elements.input import Input
from nicegui.testing import User

from asterisk_phone_management.web.utils.inputs import (
    caller_id_input,
    extension_input,
    mac_address_input,
    styled_input,
)

EXTENSION = "Enter an Extension"
MAC_ADDRESS = "Enter a MAC Address"
CALLER_ID = "Enter a Caller ID"
PLAIN = "Plain Field"


@pytest.fixture
def inputs_page(user: User) -> User:
    """Register a scratch page that renders every input factory.

    Returns:
        The simulated browser session.
    """

    @ui.page("/__test_inputs")
    def _inputs_test_page() -> None:
        """Scratch page rendering every input factory for isolated testing."""
        extension_input()
        mac_address_input()
        caller_id_input()
        styled_input(label=PLAIN)

    return user


def _field(user: User, label: str) -> Input:
    """Return the one rendered input with the given label.

    Args:
        user: The simulated browser session.
        label: The input's label.

    Returns:
        The input element.
    """
    elements = user.find(label).elements
    assert len(elements) == 1
    element = next(iter(elements))
    assert isinstance(element, Input)
    return element


async def test_inputs_render_with_expected_labels(inputs_page: User) -> None:
    """Verify every input factory renders its configured label."""
    await inputs_page.open("/__test_inputs")
    for label in (EXTENSION, MAC_ADDRESS, CALLER_ID, PLAIN):
        await inputs_page.should_see(label)


@pytest.mark.parametrize(
    ("label", "value", "error"),
    [
        (EXTENSION, "1234", None),
        (EXTENSION, "12", "Extension must be 4 digits."),
        (EXTENSION, "abcd", "Extension must be 4 digits."),
        (MAC_ADDRESS, "aa:bb:cc:dd:ee:ff", None),
        (MAC_ADDRESS, "AABB", "MAC address must be 12 digits."),
        (
            MAC_ADDRESS,
            "ZZZZZZZZZZZZ",
            "MAC address must contain hexadecimal characters.",
        ),
        (CALLER_ID, '"Jane Example" <1001>', None),
        (
            CALLER_ID,
            '"Jane" <1001>;note',
            "Caller ID cannot contain line breaks or semicolons.",
        ),
        (PLAIN, "anything; at all", None),
    ],
)
async def test_input_validates_typed_value(
    inputs_page: User, label: str, value: str, error: str | None
) -> None:
    """Verify each widget shows its validator's message for what was typed."""
    await inputs_page.open("/__test_inputs")
    inputs_page.find(label).type(value)
    field = _field(inputs_page, label)

    assert field.value == value
    assert field.validate() is (error is None)
    assert field.error == error


@pytest.mark.parametrize("label", [EXTENSION, MAC_ADDRESS, CALLER_ID])
async def test_empty_input_is_not_an_error(
    inputs_page: User, label: str
) -> None:
    """Verify an empty field isn't flagged before the user types anything."""
    await inputs_page.open("/__test_inputs")
    field = _field(inputs_page, label)

    assert field.validate()
    assert field.error is None
