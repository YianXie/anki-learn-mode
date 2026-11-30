import random

import pytest

from learn_mode.engine import (
    ANSWER_BOTH,
    ANSWER_FRONT,
    FAMILIAR,
    MASTERED,
    MC,
    NOT_STUDIED,
    TF,
    WRITTEN,
    Item,
    LearnSession,
)
from learn_mode.textutil import GradeOptions, grade_written, normalize, strip_html


def make_items(n=10):
    return [Item(id=i, front=f"term{i}", back=f"definition number {i}") for i in range(n)]


def answer_correctly(s: LearnSession):
    q = s.next_question()
    if q.qtype == MC:
        return s.submit(q.correct_index)
    if q.qtype == TF:
        return s.submit(q.statement_true)
    return s.submit(strip_html(q.answer))


def answer_wrong(s: LearnSession):
    q = s.next_question()
    if q.qtype == MC:
        return s.submit((q.correct_index + 1) % len(q.choices))
    if q.qtype == TF:
        return s.submit(not q.statement_true)
    return s.submit("completely wrong")


# ---------------------------------------------------------------- textutil


def test_strip_html_and_sound():
    assert strip_html("<b>Hello</b>&nbsp;world<br>[sound:a.mp3]") == "Hello world"


def test_normalize_ignores_case_punct_parens():
    o = GradeOptions()
    assert normalize("The Cat (feline)!", o) == "the cat"


def test_grade_exact_and_alternatives():
    o = GradeOptions()
    assert grade_written("automobile", "car; automobile", o).correct
    assert grade_written("car; automobile", "car; automobile", o).correct
    assert not grade_written("", "car", o).correct


def test_grade_typo_tolerance_only_for_longer_answers():
    o = GradeOptions()
    g = grade_written("photosynthesys", "photosynthesis", o)
    assert g.correct and g.typo
    assert not grade_written("cot", "cat", o).correct


def test_grade_accents_option():
    assert not grade_written("cafe", "café", GradeOptions(typo_tolerance=0)).correct
    assert grade_written("cafe", "café", GradeOptions(ignore_accents=True)).correct


def test_grade_spacing():
    assert grade_written("icecream", "ice cream", GradeOptions(typo_tolerance=0)).correct


# ------------------------------------------------------------------ engine


def test_requires_two_items_and_a_type():
    with pytest.raises(ValueError):
        LearnSession(make_items(1))
    with pytest.raises(ValueError):
        LearnSession(make_items(3), qtypes=[])


def test_mc_has_unique_choices_including_answer():
    s = LearnSession(make_items(), qtypes=[MC], rng=random.Random(1))
    s.start_round()
    q = s.next_question()
    assert q.qtype == MC
    assert len(q.choices) == 4
    assert len(set(q.choices)) == 4
    assert q.choices[q.correct_index] == q.answer


def test_mc_with_few_items_uses_fewer_choices():
    s = LearnSession(make_items(2), qtypes=[MC], rng=random.Random(1))
    s.start_round()
    assert len(s.next_question().choices) == 2


def test_mc_falls_back_when_no_distractors():
    items = [Item(1, "a", "same"), Item(2, "b", "Same!")]
    s = LearnSession(items, qtypes=[MC, WRITTEN], rng=random.Random(0))
    s.start_round()
    assert s.next_question().qtype == WRITTEN


def test_tf_statement_consistent():
    s = LearnSession(make_items(), qtypes=[TF], rng=random.Random(3))
    s.start_round()
    for _ in range(7):
        q = s.next_question()
        assert (q.statement == q.answer) == q.statement_true
        s.submit(q.statement_true)


def test_progression_recognition_then_written():
    s = LearnSession(make_items(3), qtypes=[MC, WRITTEN], round_size=3, rng=random.Random(0))
    s.start_round()
    types = []
    while not s.round_finished:
        types.append(s.next_question().qtype)
        answer_correctly(s)
    assert types == [MC, MC, MC]
    assert all(i.stage == FAMILIAR for i in s.items)
    s.start_round()
    while not s.round_finished:
        assert s.next_question().qtype == WRITTEN
        answer_correctly(s)
    assert s.finished


def test_wrong_answer_resets_and_requeues():
    s = LearnSession(make_items(3), qtypes=[MC], round_size=3, rng=random.Random(0))
    s.start_round()
    r = answer_wrong(s)
    item = r.question.item
    assert item.stage == NOT_STUDIED and item.misses == 1
    assert s.queue[-1] is item
    # Round continues until every item answered correctly once.
    count = 0
    while not s.round_finished:
        answer_correctly(s)
        count += 1
    assert count == 3


def test_full_session_terminates_all_mastered():
    s = LearnSession(make_items(20), rng=random.Random(5))
    rounds = 0
    rng = random.Random(9)
    while s.start_round():
        rounds += 1
        while not s.round_finished:
            (answer_correctly if rng.random() < 0.7 else answer_wrong)(s)
        assert rounds < 200
    assert s.finished
    assert all(i.stage == MASTERED for i in s.items)
    p = s.progress()
    assert p["mastered"] == 20 and p["answered"] >= 40


def test_override_written():
    s = LearnSession(make_items(3), qtypes=[WRITTEN], round_size=3, rng=random.Random(0))
    s.start_round()
    r = answer_wrong(s)
    item = r.question.item
    assert item in s.queue
    r2 = s.override_last()
    assert r2.correct and item.stage == FAMILIAR and item.misses == 0
    assert item not in s.queue
    assert s.override_last() is None  # only once


def test_dont_know_is_wrong():
    s = LearnSession(make_items(3), qtypes=[MC], rng=random.Random(0))
    s.start_round()
    s.next_question()
    assert not s.submit(None).correct


def test_answer_with_front_and_both():
    s = LearnSession(make_items(), qtypes=[WRITTEN], answer_with=ANSWER_FRONT, rng=random.Random(0))
    s.start_round()
    q = s.next_question()
    assert q.answer.startswith("term") and q.prompt.startswith("definition")
    s = LearnSession(make_items(), qtypes=[MC], answer_with=ANSWER_BOTH, rng=random.Random(0))
    sides = set()
    s.start_round()
    while not s.round_finished:
        sides.add(s.next_question().answer_side)
        answer_correctly(s)
    assert len(sides) == 2


def test_round_progress_and_restart_missed():
    s = LearnSession(make_items(5), qtypes=[MC], round_size=5, rng=random.Random(0))
    s.start_round()
    assert s.progress()["roundDone"] == 0
    answer_wrong(s)
    answer_correctly(s)
    assert s.progress()["roundDone"] == 1
    while not s.round_finished:
        answer_correctly(s)
    s.restart(only_missed=True)
    assert len(s.items) == 1 and s.items[0].misses == 0


def test_mathjax_answer_is_gradeable():
    o = GradeOptions()
    assert normalize(r"\(x^2\)", o) == "x 2"
    assert grade_written("x^2", r"\(x^2\)", o).correct
    assert grade_written(r"\(x^2\)", r"\(x^2\)", o).correct


def test_parentheses_only_answer_kept():
    assert grade_written("(a)", "(a)", GradeOptions()).correct


def test_image_only_answer_never_written():
    items = make_items(5) + [Item(99, "picture", '<img src="a.png">')]
    s = LearnSession(items, qtypes=[WRITTEN], round_size=6, rng=random.Random(0))
    s.start_round()
    while not s.round_finished:
        q = s.next_question()
        if q.item.id == 99:
            assert q.qtype == MC
        answer_correctly(s)


def test_every_item_reaches_mastery_when_answered_correctly():
    items = make_items(6) + [Item(50, "sq", r"\(x^2\)"), Item(51, "img", '<img src="b.png">')]
    s = LearnSession(items, rng=random.Random(2))
    n = 0
    while s.start_round():
        while not s.round_finished:
            answer_correctly(s)
            n += 1
    assert s.finished and n == 2 * len(items)
