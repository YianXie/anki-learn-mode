"""Text helpers: HTML stripping, answer normalization and fuzzy grading.

Pure Python (no Anki imports) so it can be unit-tested outside Anki.
"""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

_SOUND_RE = re.compile(r"\[sound:[^\]]*\]")
_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_RE = re.compile(r"<\s*(br|/div|/p|/li|/tr)\b[^>]*>", re.IGNORECASE)
_STYLE_SCRIPT_RE = re.compile(r"<(style|script)\b.*?</\1>", re.IGNORECASE | re.DOTALL)
_MATH_DELIM_RE = re.compile(r"\\[()\[\]]")
_PAREN_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WS_RE = re.compile(r"\s+")


def strip_sound(text: str) -> str:
    return _SOUND_RE.sub("", text)


def strip_html(text: str) -> str:
    """Convert field HTML to plain text (keeps line breaks as spaces)."""
    text = strip_sound(text)
    text = _STYLE_SCRIPT_RE.sub("", text)
    text = _BLOCK_RE.sub(" ", text)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text).replace("\xa0", " ")
    return _WS_RE.sub(" ", text).strip()


def has_media(text: str) -> bool:
    return bool(re.search(r"<img\b", text, re.IGNORECASE))


@dataclass
class GradeOptions:
    ignore_accents: bool = False
    ignore_parentheses: bool = True
    typo_tolerance: float = 0.85  # 0 disables fuzzy matching
    alternative_separators: str = ";/"


def normalize(text: str, opts: GradeOptions) -> str:
    text = _MATH_DELIM_RE.sub(" ", strip_html(text))  # MathJax \( \) \[ \]
    if opts.ignore_parentheses:
        stripped = _PAREN_RE.sub(" ", text)
        # Don't let an answer that is *only* parentheses become empty.
        if _PUNCT_RE.sub("", stripped).strip():
            text = stripped
    text = unicodedata.normalize("NFKC", text).casefold()
    if opts.ignore_accents:
        text = "".join(
            c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
        )
    text = _PUNCT_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def alternatives(answer: str, opts: GradeOptions) -> list[str]:
    """All acceptable normalized forms of an answer.

    The whole answer is always accepted. If the answer contains one of the
    separators (e.g. "car; automobile"), each part is accepted on its own too.
    """
    plain = strip_html(answer)
    forms = [normalize(plain, opts)]
    if opts.alternative_separators:
        pattern = "[" + re.escape(opts.alternative_separators) + "]"
        parts = [p for p in re.split(pattern, plain) if p.strip()]
        if len(parts) > 1:
            forms.extend(normalize(p, opts) for p in parts)
    seen: list[str] = []
    for f in forms:
        if f and f not in seen:
            seen.append(f)
    return seen


@dataclass
class Grade:
    correct: bool
    typo: bool = False  # accepted, but not an exact match


def grade_written(response: str, answer: str, opts: GradeOptions) -> Grade:
    given = normalize(response, opts)
    if not given:
        return Grade(False)
    forms = alternatives(answer, opts)
    if given in forms:
        return Grade(True)
    # Ignore spacing differences entirely ("ice cream" == "icecream").
    squashed = given.replace(" ", "")
    if any(squashed == f.replace(" ", "") for f in forms):
        return Grade(True)
    if opts.typo_tolerance > 0:
        for f in forms:
            # Short answers must be exact: one wrong letter in "cat" is a different word.
            if len(f) >= 4 and SequenceMatcher(None, given, f).ratio() >= opts.typo_tolerance:
                return Grade(True, typo=True)
    return Grade(False)
