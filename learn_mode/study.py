"""The study window: an Anki webview driven by a LearnSession."""

from __future__ import annotations

import json
import os

from aqt import mw
from aqt.operations import CollectionOp
from aqt.qt import QDialog, QVBoxLayout, Qt
from aqt.utils import restoreGeom, saveGeom, tooltip
from aqt.webview import AnkiWebView

from .engine import LearnSession

WEB_DIR = os.path.join(os.path.dirname(__file__), "web")
GEOM_KEY = "learn_mode_study"

# Keep Python references to open windows so they are not garbage-collected.
_open: list["StudyWindow"] = []


def _read(name: str) -> str:
    with open(os.path.join(WEB_DIR, name), encoding="utf-8") as f:
        return f.read()


class StudyWindow(QDialog):
    def __init__(self, session: LearnSession, title: str, config: dict, parent=None) -> None:
        super().__init__(parent or mw, Qt.WindowType.Window)
        self.session = session
        self.config = config
        self.view = "loading"
        self.tagged_note = ""
        self._tagged = False
        self.setWindowTitle(f"Learn — {title}")
        self.setMinimumSize(560, 520)
        self.resize(900, 760)
        restoreGeom(self, GEOM_KEY)
        _open.append(self)

        self.web = AnkiWebView(parent=self, title="learn_mode")
        self.web.set_bridge_command(self._on_bridge, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.web)

        body = (
            f"<style>{_read('learn.css')}</style>"
            '<div id="app"></div>'
            f"<script>{_read('learn.js')}</script>"
        )
        self.web.stdHtml(
            body,
            js=["js/mathjax.js", "js/vendor/mathjax/tex-chtml-full.js"],
            context=self,
        )

    # --------------------------------------------------------------- bridge

    def _on_bridge(self, cmd: str):
        if not cmd.startswith("learn:"):
            return None
        try:
            msg = json.loads(cmd[len("learn:"):])
        except ValueError:
            return None
        action = msg.get("cmd")
        s = self.session
        if action == "ready":
            if self.view == "loading":
                self._advance()
            else:
                self._rerender()
        elif action == "answer" and self.view == "question":
            value = None if msg.get("dontKnow") else msg.get("value")
            result = s.submit(value)
            self._feedback(result)
        elif action == "override" and self.view == "feedback":
            result = s.override_last()
            if result is not None:
                tooltip("Counted as correct", parent=self)
                self._advance()
        elif action == "next" and self.view in ("feedback", "round"):
            self._advance()
        elif action == "restart" and self.view == "finished":
            only_missed = bool(msg.get("missed"))
            if only_missed and not s.missed_items():
                return None
            s.restart(only_missed=only_missed)
            self.view = "loading"
            self._advance()
        elif action == "close":
            self.close()
        return None

    # ---------------------------------------------------------------- views

    def _push(self, state: dict) -> None:
        self.view = state["view"]
        self._last_state = state
        self.web.eval(f"LM.render({json.dumps(state)})")

    def _rerender(self) -> None:
        state = getattr(self, "_last_state", None)
        if state:
            self.web.eval(f"LM.render({json.dumps(state)})")

    def _advance(self) -> None:
        """Move to whatever comes after the current view."""
        s = self.session
        if s.current is None and s.round_finished:
            if s.finished:
                self._finish()
                return
            if self.view == "feedback":  # a round just ended
                self._push(
                    {"view": "round", "items": s.round_summary(), "progress": s.progress()}
                )
                return
            s.start_round()
        q = s.next_question()
        self._push({"view": "question", "question": q.to_dict(), "progress": s.progress()})

    def _feedback(self, result) -> None:
        self._push(
            {
                "view": "feedback",
                "result": result.to_dict(),
                "progress": self.session.progress(),
                "autoAdvance": int(self.config.get("auto_advance_ms", 900)),
            }
        )

    def _finish(self) -> None:
        s = self.session
        self._tag_missed()
        missed = s.missed_items()
        self._push(
            {
                "view": "finished",
                "progress": s.progress(),
                "missed": [
                    {"front": i.front, "back": i.back, "stage": i.stage, "misses": i.misses}
                    for i in missed[:30]
                ],
                "taggedNote": self.tagged_note,
            }
        )

    # -------------------------------------------------------------- tagging

    def _tag_missed(self) -> None:
        if self._tagged or not self.config.get("tag_missed"):
            return
        nids = [i.id for i in self.session.items if i.misses]
        if not nids:
            return
        tag = self.config.get("missed_tag") or "LearnMode::missed"
        self._tagged = True
        self.tagged_note = f"Missed notes were tagged “{tag}”."
        CollectionOp(parent=mw, op=lambda col: col.tags.bulk_add(nids, tag)).run_in_background()

    # ---------------------------------------------------------------- close

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self.session.total_answered:
            self._tag_missed()
        saveGeom(self, GEOM_KEY)
        self.web.cleanup()
        if self in _open:
            _open.remove(self)
        super().closeEvent(event)

    def reject(self) -> None:  # Esc key
        self.close()
