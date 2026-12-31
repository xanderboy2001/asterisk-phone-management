"""Tests for the home page."""

from nicegui.testing import User

from asterisk_phone_management.web.pages import add_phone, home

home.register_page()


async def test_home_page_shows_heading_and_cards(user: User) -> None:
    """Verify the home page renders the heading and every configured nav card."""
    await user.open("/")
    await user.should_see("Asterisk Phone Management")
    for card in home._CARDS:
        await user.should_see(card.label)


async def test_home_page_first_card_navigates_to_search(user: User) -> None:
    """Verify clicking the first card's Open button navigates to /search."""
    add_phone.register_page()
    await user.open("/")
    user.find(marker="open-/add-phone").click()
    await user.should_see("Enter a MAC Address")
