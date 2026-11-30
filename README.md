# Learn Mode for Anki

Study any Anki deck in rounds of **multiple-choice**, **true/false** and **written** questions. Each term repeats until you've mastered it.

## Install
Double-click `learn_mode.ankiaddon`, or in Anki use **Tools → Add-ons → Install from file…**. Then restart Anki. Built and tested against Anki 26.09.4 (needs 23.10 or newer).

## Use
- **Tools → Learn Mode…** (Ctrl+Shift+L), or
- the **Learn** button at the bottom of a deck's overview screen (or press `L` there), or
- the gear menu next to a deck → **Learn Mode**.

Pick the deck, an optional filter (`tag:ch3`, `is:due`, …), the question types, the direction, and which fields count as the front and back for each note type.

## How it works
- Every term starts unknown. A correct **recognition** answer (multiple choice or true/false) makes it *Familiar*. A correct **written** answer then makes it *Mastered*. If Written is off, a second recognition question does the job.
- A wrong answer resets the term and puts it back at the end of the current round.
- Each round has 7 terms by default. A summary shows after each round, and the final screen lists accuracy and the terms you missed most, with **Study missed terms again**.
- Wrong options come from other notes in the same selection, preferring answers of similar length.
- Written grading ignores case, punctuation, extra spaces and (by default) text in parentheses. Minor typos are accepted on answers of 4+ characters. `car; automobile` accepts either word. You can also use **Override: I was correct**.
- Keyboard: `1`–`4` choose, `T`/`F` for true/false, `0` = don't know, `Enter`/`Space` = continue.

It's practice only: it never changes your review schedule. The optional "Tag notes I miss" setting adds `LearnMode::missed` to missed notes.

## Limitations
Cloze notes are skipped. Audio is stripped. MathJax and images display, but answers that are only an image are never asked as written questions.

## Development
`learn_mode/engine.py` and `textutil.py` are plain Python (no Anki imports). Run their tests with `pytest tests`.
