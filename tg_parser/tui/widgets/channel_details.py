from __future__ import annotations

from textual.widgets import Static

from ...state import ChannelState


class ChannelDetails(Static):
    """MainScreen right panel: details of the selected channel."""

    DEFAULT_CSS = """
    ChannelDetails {
        height: auto;
        padding: 1 2;
        border: round $primary;
    }
    """

    def show(self, ch: ChannelState | None) -> None:
        if ch is None:
            self.update(
                "[dim]Выделите канал слева (↑/↓), чтобы увидеть детали.\n"
                "Если список пуст — нажмите [b]p[/b], чтобы выбрать каналы из ваших подписок.[/dim]"
            )
            return
        lines = [
            f"[b]{ch.title or ch.ref}[/b]",
            f"ref: {ch.ref}",
            f"slug: {ch.slug or '-'}",
            f"id: {ch.id if ch.id is not None else '-'}",
            "",
            f"last_message_id: {ch.last_message_id}",
            f"first_message_id: {ch.first_message_id if ch.first_message_id is not None else '-'}",
            f"total_saved: {ch.total_saved}",
            f"last_synced_at: {ch.last_synced_at or '[dim]никогда[/dim]'}",
            f"added_at: {ch.added_at or '-'}",
        ]
        self.update("\n".join(lines))
