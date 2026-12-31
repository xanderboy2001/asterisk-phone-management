"""Application shell for the Asterisk Phone Management TUI."""

from typing import ClassVar

from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.markup import escape
from textual.widgets import DataTable, Footer, Header, Input, Static
from typing_extensions import override

from asterisk_phone_management.tui.phone_info import get_phones_list

COLUMNS = ("Exten", "MAC", "Caller ID")


class PhoneApp(App[None]):
    """Manage Cisco phones registered with Asterisk."""

    TITLE = "Asterisk Phone Manager"
    CSS_PATH = "app.tcss"
    AUTO_FOCUS = "DataTable"
    phones: list[tuple[str, str, str]]
    BINDINGS: ClassVar[list[BindingType]] = [
        ("s", "search", "Search"),
        ("a", "todo('Add')", "Add"),
        ("p", "todo('Replace')", "Replace"),
        ("b", "todo('Reboot')", "Reboot"),
        ("d", "todo('Delete')", "Delete"),
        ("l", "todo('Reload')", "Reload"),
        ("q", "quit", "Quit"),
    ]

    @override
    def compose(self) -> ComposeResult:
        """Build the widgets for the main screen.

        Yields:
            The header, search bar, phone table, details panel, and footer.
        """
        yield Header()
        yield Input(placeholder="Search phones")
        yield DataTable()
        yield Static("Select a phone to see details", id="details")
        yield Footer()

    def on_mount(self) -> None:
        """Apply the theme and fill the phone table."""
        self.theme = "dracula"
        self.query_one("#details", Static).border_title = "Details"
        table = self.query_one(DataTable)
        table.cursor_type = "row"
        table.add_columns(*COLUMNS)
        self.phones = [
            (str(phone.extension), phone.mac_address, phone.caller_id)
            for phone in get_phones_list()
        ]
        self.show_phones("")

    def show_phones(self, query: str) -> None:
        """Show only the phones that match a search query.

        Args:
            query: Text to find in any field, ignoring case.
        """
        table = self.query_one(DataTable)
        table.clear()
        for phone in self.phones:
            if any(query.casefold() in field.casefold() for field in phone):
                table.add_row(*phone, key=phone[1])
        if not table.row_count:
            self.query_one("#details", Static).update("No matching phones")

    def on_input_changed(self, event: Input.Changed) -> None:
        """Filter the table as the user types.

        Args:
            event: Message containing the current search text.
        """
        self.show_phones(event.input.value)

    def on_input_submitted(self) -> None:
        """Move focus to the table when Enter is pressed in the search bar."""
        self.query_one(DataTable).focus()

    def on_data_table_row_highlighted(
        self, event: DataTable.RowHighlighted
    ) -> None:
        """Show details for the highlighted phone.

        Args:
            event: Message identifying the highlighted row.
        """
        exten, mac, caller_id = (
            escape(str(cell))
            for cell in event.data_table.get_row(event.row_key)
        )
        self.query_one("#details", Static).update(
            f"[b]{exten} · {caller_id}[/b]\nMAC: {mac}"
        )

    def action_search(self) -> None:
        """Focus the search bar."""
        self.query_one(Input).focus()

    def action_todo(self, feature: str) -> None:
        """Report that a feature is not available yet.

        Args:
            feature: Name of the unfinished feature.
        """
        self.notify(f"{feature} is not implemented yet")


if __name__ == "__main__":
    PhoneApp().run()
