"""Setup dialog: pick deck, question types, fields and options."""

from __future__ import annotations

from aqt import mw
from aqt.qt import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTimer,
    QVBoxLayout,
    QWidget,
)
from aqt.utils import showWarning

from . import collect
from .engine import ANSWER_BACK, ANSWER_BOTH, ANSWER_FRONT, MC, TF, WRITTEN, LearnSession
from .textutil import GradeOptions

ANSWER_CHOICES = [
    (ANSWER_BACK, "Answer with the back (see front)"),
    (ANSWER_FRONT, "Answer with the front (see back)"),
    (ANSWER_BOTH, "Both directions (mixed)"),
]


def get_config() -> dict:
    return mw.addonManager.getConfig(__name__) or {}


def save_config(cfg: dict) -> None:
    mw.addonManager.writeConfig(__name__, cfg)


class SetupDialog(QDialog):
    def __init__(self, deck_id: int | None = None, parent=None) -> None:
        super().__init__(parent or mw)
        self.setWindowTitle("Learn Mode")
        self.setMinimumWidth(520)
        self.cfg = get_config()
        self.selection: collect.Selection | None = None
        self.field_combos: dict[int, tuple[QComboBox, QComboBox]] = {}

        root = QVBoxLayout(self)

        # --- what to study
        src = QGroupBox("Study")
        form = QFormLayout(src)
        self.deck = QComboBox()
        names = sorted(mw.col.decks.all_names_and_ids(), key=lambda d: d.name.lower())
        for d in names:
            self.deck.addItem(d.name, d.id)
        current = deck_id if deck_id is not None else mw.col.decks.get_current_id()
        idx = self.deck.findData(current)
        self.deck.setCurrentIndex(max(0, idx))
        form.addRow("Deck:", self.deck)
        self.search = QLineEdit(self.cfg.get("extra_search", ""))
        self.search.setPlaceholderText("Optional filter, e.g. tag:chapter1 or is:due")
        form.addRow("Filter:", self.search)
        self.count_label = QLabel()
        self.count_label.setWordWrap(True)
        form.addRow("", self.count_label)
        root.addWidget(src)

        # --- question types
        qt_box = QGroupBox("Question types")
        qt_row = QHBoxLayout(qt_box)
        enabled = set(self.cfg.get("question_types", [MC, TF, WRITTEN]))
        self.cb_mc = QCheckBox("Multiple choice")
        self.cb_tf = QCheckBox("True / False")
        self.cb_wr = QCheckBox("Written")
        for cb, key in ((self.cb_mc, MC), (self.cb_tf, TF), (self.cb_wr, WRITTEN)):
            cb.setChecked(key in enabled)
            qt_row.addWidget(cb)
        root.addWidget(qt_box)

        # --- answer direction / round size
        opt_box = QGroupBox("Options")
        opt = QFormLayout(opt_box)
        self.answer_with = QComboBox()
        for key, label in ANSWER_CHOICES:
            self.answer_with.addItem(label, key)
        self.answer_with.setCurrentIndex(
            max(0, self.answer_with.findData(self.cfg.get("answer_with", ANSWER_BACK)))
        )
        opt.addRow("Direction:", self.answer_with)
        self.round_size = QSpinBox()
        self.round_size.setRange(2, 100)
        self.round_size.setValue(int(self.cfg.get("round_size", 7)))
        opt.addRow("Terms per round:", self.round_size)
        self.cb_typos = QCheckBox("Accept minor typos in written answers")
        self.cb_typos.setChecked(float(self.cfg.get("typo_tolerance", 0.85)) > 0)
        self.cb_accents = QCheckBox("Ignore accents (é = e)")
        self.cb_accents.setChecked(bool(self.cfg.get("ignore_accents", False)))
        self.cb_parens = QCheckBox("Ignore text in (parentheses) when grading")
        self.cb_parens.setChecked(bool(self.cfg.get("ignore_parentheses", True)))
        self.cb_susp = QCheckBox("Include suspended cards")
        self.cb_susp.setChecked(bool(self.cfg.get("include_suspended", False)))
        self.cb_tag = QCheckBox("Tag notes I miss (so I can find them later)")
        self.cb_tag.setChecked(bool(self.cfg.get("tag_missed", False)))
        for cb in (self.cb_typos, self.cb_accents, self.cb_parens, self.cb_susp, self.cb_tag):
            opt.addRow("", cb)
        root.addWidget(opt_box)

        # --- field mapping (one row per note type in the selection)
        self.fields_box = QGroupBox("Fields")
        self.fields_layout = QFormLayout(self.fields_box)
        root.addWidget(self.fields_box)

        note = QLabel("Practice only: this does not change your Anki review schedule.")
        note.setStyleSheet("color: gray; font-size: 11px;")
        root.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.start_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.start_btn.setText("Start learning")
        buttons.accepted.connect(self.start)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        # Debounce typing in the filter box.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _: self._timer.start())
        self.deck.currentIndexChanged.connect(lambda _: self.refresh())
        self.cb_susp.toggled.connect(lambda _: self.refresh())
        self.refresh()

    # ------------------------------------------------------------ selection

    def _search_string(self) -> str:
        return collect.build_search(
            mw.col, self.deck.currentText(), self.search.text(), self.cb_susp.isChecked()
        )

    def refresh(self) -> None:
        self._save_field_choices()
        try:
            self.selection = collect.scan(mw.col, self._search_string())
        except Exception as e:  # invalid search syntax
            self.selection = None
            self.count_label.setText(f"<span style='color:#e5484d'>Invalid filter: {e}</span>")
            self.start_btn.setEnabled(False)
            self._rebuild_fields()
            return
        sel = self.selection
        n = sum(sel.counts.values())
        text = f"<b>{n}</b> note{'s' if n != 1 else ''} will be studied."
        if sel.cloze_skipped:
            text += f" ({sel.cloze_skipped} cloze notes are skipped.)"
        self.count_label.setText(text)
        self.start_btn.setEnabled(n >= 2)
        self._rebuild_fields()

    def _rebuild_fields(self) -> None:
        while self.fields_layout.rowCount():
            self.fields_layout.removeRow(0)
        self.field_combos.clear()
        if not self.selection or not self.selection.notetypes:
            self.fields_box.setVisible(False)
            return
        self.fields_box.setVisible(True)
        field_map = self.cfg.get("field_map", {})
        for mid, nt in self.selection.notetypes.items():
            names = collect.field_names(nt)
            front, back = collect.resolve_fields(nt, field_map)
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            fc, bc = QComboBox(), QComboBox()
            fc.addItems(names)
            bc.addItems(names)
            fc.setCurrentText(front)
            bc.setCurrentText(back)
            h.addWidget(QLabel("Front:"))
            h.addWidget(fc, 1)
            h.addWidget(QLabel("Back:"))
            h.addWidget(bc, 1)
            label = f"{nt['name']} ({self.selection.counts.get(mid, 0)})"
            self.fields_layout.addRow(label, row)
            self.field_combos[mid] = (fc, bc)

    def _save_field_choices(self) -> None:
        field_map = self.cfg.setdefault("field_map", {})
        for mid, (fc, bc) in self.field_combos.items():
            field_map[str(mid)] = [fc.currentText(), bc.currentText()]

    # ---------------------------------------------------------------- start

    def _collect_config(self) -> dict:
        self._save_field_choices()
        cfg = self.cfg
        cfg["question_types"] = [
            k for cb, k in ((self.cb_mc, MC), (self.cb_tf, TF), (self.cb_wr, WRITTEN)) if cb.isChecked()
        ]
        cfg["answer_with"] = self.answer_with.currentData()
        cfg["round_size"] = self.round_size.value()
        cfg["typo_tolerance"] = 0.85 if self.cb_typos.isChecked() else 0
        cfg["ignore_accents"] = self.cb_accents.isChecked()
        cfg["ignore_parentheses"] = self.cb_parens.isChecked()
        cfg["include_suspended"] = self.cb_susp.isChecked()
        cfg["tag_missed"] = self.cb_tag.isChecked()
        cfg["extra_search"] = self.search.text()
        return cfg

    def start(self) -> None:
        cfg = self._collect_config()
        if not cfg["question_types"]:
            showWarning("Pick at least one question type.", parent=self)
            return
        for mid, (fc, bc) in self.field_combos.items():
            if fc.currentText() == bc.currentText():
                nt = self.selection.notetypes[mid]
                showWarning(
                    f"Front and back use the same field for note type “{nt['name']}”.",
                    parent=self,
                )
                return
        save_config(cfg)
        items, skipped = collect.load_items(mw.col, self.selection, cfg.get("field_map", {}))
        if len(items) < 2:
            showWarning(
                "Learn mode needs at least 2 notes with both a front and a back.", parent=self
            )
            return
        session = LearnSession(
            items,
            qtypes=cfg["question_types"],
            answer_with=cfg["answer_with"],
            round_size=cfg["round_size"],
            num_choices=int(cfg.get("num_choices", 4)),
            grade_options=GradeOptions(
                ignore_accents=cfg["ignore_accents"],
                ignore_parentheses=cfg["ignore_parentheses"],
                typo_tolerance=float(cfg["typo_tolerance"]),
                alternative_separators=str(cfg.get("alternative_separators", ";/")),
            ),
        )
        from .study import StudyWindow

        title = self.deck.currentText()
        if skipped:
            title += f"  ({skipped} empty notes skipped)"
        win = StudyWindow(session, title, cfg)
        win.show()
        self.accept()
