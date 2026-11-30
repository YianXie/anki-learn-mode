"""Learn Mode for Anki: multiple-choice, true/false and written practice
rounds that repeat each term until it is mastered."""

from aqt import mw

if mw is not None:
    from . import main

    main.setup()
