"""Menu entries and hooks."""

from __future__ import annotations

from aqt import gui_hooks, mw
from aqt.qt import QAction, QKeySequence


def open_learn(deck_id: int | None = None) -> None:
    if mw.col is None:
        return
    from .dialog import SetupDialog

    SetupDialog(deck_id=deck_id).exec()


def _on_deck_options_menu(menu, deck_id: int) -> None:
    action = menu.addAction("Learn Mode")
    action.triggered.connect(lambda: open_learn(deck_id))


def _on_overview_bottom(link_handler, links):
    links.append(["L", "learn_mode", "Learn"])

    def handler(url: str) -> bool:
        if url == "learn_mode":
            open_learn(mw.col.decks.get_current_id())
            return False
        return link_handler(url)

    return handler


def _on_overview_shortcuts(state: str, shortcuts: list) -> None:
    if state == "overview":
        shortcuts.append(("l", lambda: open_learn(mw.col.decks.get_current_id())))


def setup() -> None:
    action = QAction("Learn Mode…", mw)
    action.setShortcut(QKeySequence("Ctrl+Shift+L"))
    action.triggered.connect(lambda: open_learn())
    mw.form.menuTools.addAction(action)

    gui_hooks.deck_browser_will_show_options_menu.append(_on_deck_options_menu)
    gui_hooks.overview_will_render_bottom.append(_on_overview_bottom)
    gui_hooks.state_shortcuts_will_change.append(_on_overview_shortcuts)
