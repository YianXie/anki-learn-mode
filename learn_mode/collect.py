"""Turning an Anki deck/search into Learn-mode items."""

from __future__ import annotations

from dataclasses import dataclass, field

from anki.collection import Collection, SearchNode
from anki.models import NotetypeDict

from .engine import Item
from .textutil import has_media, strip_html, strip_sound

MODEL_CLOZE = 1


def build_search(col: Collection, deck_name: str, extra: str, include_suspended: bool) -> str:
    parts = [col.build_search_string(SearchNode(deck=deck_name))]
    if not include_suspended:
        parts.append("-is:suspended")
    if extra.strip():
        parts.append(f"({extra.strip()})")
    return " ".join(parts)


def default_fields(nt: NotetypeDict) -> tuple[str, str]:
    names = [f["name"] for f in nt["flds"]]
    if len(names) == 1:
        return names[0], names[0]
    return names[0], names[1]


def field_names(nt: NotetypeDict) -> list[str]:
    return [f["name"] for f in nt["flds"]]


def resolve_fields(nt: NotetypeDict, field_map: dict) -> tuple[str, str]:
    names = field_names(nt)
    saved = field_map.get(str(nt["id"]))
    if saved and len(saved) == 2 and saved[0] in names and saved[1] in names:
        return saved[0], saved[1]
    return default_fields(nt)


@dataclass
class Selection:
    note_ids: list[int]
    notetypes: dict[int, NotetypeDict] = field(default_factory=dict)  # id -> notetype
    counts: dict[int, int] = field(default_factory=dict)  # notetype id -> notes
    cloze_skipped: int = 0


def scan(col: Collection, search: str) -> Selection:
    """Find notes for a search and group them by notetype (cheap: no note loads)."""
    nids = list(col.find_notes(search))
    sel = Selection(note_ids=nids)
    if not nids:
        return sel
    ids = ",".join(str(n) for n in nids)
    for mid, cnt in col.db.all(f"select mid, count() from notes where id in ({ids}) group by mid"):
        nt = col.models.get(mid)
        if nt is None:
            continue
        if nt.get("type") == MODEL_CLOZE:
            sel.cloze_skipped += cnt
            continue
        sel.notetypes[mid] = nt
        sel.counts[mid] = cnt
    return sel


def _usable(html: str) -> bool:
    return bool(strip_html(html)) or has_media(html)


def load_items(col: Collection, sel: Selection, field_map: dict) -> tuple[list[Item], int]:
    """Returns (items, number of notes skipped because a side was empty)."""
    items: list[Item] = []
    skipped = 0
    resolved = {mid: resolve_fields(nt, field_map) for mid, nt in sel.notetypes.items()}
    for nid in sel.note_ids:
        note = col.get_note(nid)
        mapping = resolved.get(note.mid)
        if mapping is None:
            continue  # cloze or unknown notetype
        front = strip_sound(note[mapping[0]]).strip()
        back = strip_sound(note[mapping[1]]).strip()
        if not (_usable(front) and _usable(back)) or mapping[0] == mapping[1]:
            skipped += 1
            continue
        items.append(Item(id=nid, front=front, back=back))
    return items, skipped
