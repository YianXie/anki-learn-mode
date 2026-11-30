"""Learn-mode session engine (pure Python, no Anki imports).

Model (modelled on "learn until mastered" study modes):

* Every note becomes an ``Item`` with a front and a back.
* Each item moves through stages: 0 = not yet known, 1 = familiar, 2 = mastered.
  - Stage 0 is asked as a *recognition* question (multiple choice / true-false).
  - Stage 1 is asked as a *recall* question (written) when written is enabled,
    otherwise as another recognition question.
  - A correct answer moves the item up one stage; a wrong answer drops it back
    to stage 0 and re-queues it at the end of the current round.
* Study happens in rounds of ``round_size`` items. A round ends once every item
  in it has been answered correctly once. The session ends when all items are
  mastered.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Iterable

from .textutil import Grade, GradeOptions, grade_written, normalize, strip_html

MC = "mc"
TF = "tf"
WRITTEN = "written"
ALL_TYPES = (MC, TF, WRITTEN)

# Which side the learner has to produce.
ANSWER_BACK = "back"  # see front, answer with back (term -> definition)
ANSWER_FRONT = "front"  # see back, answer with front
ANSWER_BOTH = "both"  # random per question

NOT_STUDIED, FAMILIAR, MASTERED = 0, 1, 2


@dataclass
class Item:
    id: int  # note id
    front: str  # field HTML
    back: str
    card_id: int = 0
    stage: int = NOT_STUDIED
    seen: bool = False
    misses: int = 0
    correct: int = 0

    def side(self, name: str) -> str:
        return self.front if name == ANSWER_FRONT else self.back


@dataclass
class Question:
    item: Item
    qtype: str
    answer_side: str  # ANSWER_FRONT or ANSWER_BACK
    prompt: str  # HTML shown as the question
    answer: str  # HTML of the correct answer
    choices: list[str] = field(default_factory=list)  # MC
    correct_index: int = -1  # MC
    statement: str = ""  # TF: proposed answer
    statement_true: bool = True  # TF

    def to_dict(self) -> dict:
        return {
            "qtype": self.qtype,
            "prompt": self.prompt,
            "promptLabel": "Definition" if self.answer_side == ANSWER_FRONT else "Term",
            "answerLabel": "term" if self.answer_side == ANSWER_FRONT else "definition",
            "choices": self.choices,
            "statement": self.statement,
            "stage": self.item.stage,
        }


@dataclass
class Result:
    correct: bool
    question: Question
    typo: bool = False
    response: str = ""
    overridable: bool = False  # written answers marked wrong can be overridden
    stage_before: int = NOT_STUDIED

    def to_dict(self) -> dict:
        q = self.question
        return {
            "correct": self.correct,
            "typo": self.typo,
            "response": self.response,
            "answer": q.answer,
            "qtype": q.qtype,
            "correctIndex": q.correct_index,
            "statementTrue": q.statement_true,
            "overridable": self.overridable,
            "mastered": q.item.stage == MASTERED,
        }


class LearnSession:
    def __init__(
        self,
        items: Iterable[Item],
        qtypes: Iterable[str] = ALL_TYPES,
        answer_with: str = ANSWER_BACK,
        round_size: int = 7,
        num_choices: int = 4,
        grade_options: GradeOptions | None = None,
        rng: random.Random | None = None,
        shuffle: bool = True,
    ) -> None:
        self.items: list[Item] = list(items)
        if len(self.items) < 2:
            raise ValueError("Learn mode needs at least 2 notes.")
        self.qtypes = [t for t in ALL_TYPES if t in set(qtypes)]
        if not self.qtypes:
            raise ValueError("Enable at least one question type.")
        self.answer_with = answer_with
        self.round_size = max(1, round_size)
        self.num_choices = max(2, num_choices)
        self.grade_options = grade_options or GradeOptions()
        self.rng = rng or random.Random()
        if shuffle:
            self.rng.shuffle(self.items)

        self.round_number = 0
        self.round_items: list[Item] = []
        self.queue: list[Item] = []
        self.current: Question | None = None
        self.last_result: Result | None = None
        self.total_answered = 0
        self.total_correct = 0
        self._last_recognition: str | None = None

    # ------------------------------------------------------------------ state

    @property
    def finished(self) -> bool:
        return all(i.stage == MASTERED for i in self.items)

    @property
    def round_finished(self) -> bool:
        return not self.queue and self.current is None

    def progress(self) -> dict:
        counts = {NOT_STUDIED: 0, FAMILIAR: 0, MASTERED: 0}
        for i in self.items:
            counts[i.stage] += 1
        return {
            "total": len(self.items),
            "notStudied": sum(1 for i in self.items if i.stage == NOT_STUDIED and not i.seen),
            "learning": sum(1 for i in self.items if i.stage != MASTERED and i.seen),
            "familiar": counts[FAMILIAR],
            "mastered": counts[MASTERED],
            "round": self.round_number,
            "roundTotal": len(self.round_items),
            "roundDone": self._round_done(),
            "answered": self.total_answered,
            "correct": self.total_correct,
        }

    def _round_done(self) -> int:
        pending = {id(i) for i in self.queue}
        if self.current is not None:
            pending.add(id(self.current.item))
        return sum(1 for i in self.round_items if id(i) not in pending)

    # ----------------------------------------------------------------- rounds

    def start_round(self) -> bool:
        """Pick the next batch of unmastered items. Returns False when done."""
        pending = [i for i in self.items if i.stage != MASTERED]
        if not pending:
            return False
        # Items already in progress first, then ones never seen; keep deck order otherwise.
        pending.sort(key=lambda i: (0 if i.seen else 1, -i.stage))
        self.round_items = pending[: self.round_size]
        self.queue = list(self.round_items)
        self.rng.shuffle(self.queue)
        self.round_number += 1
        return True

    def round_summary(self) -> list[dict]:
        return [
            {
                "front": i.front,
                "back": i.back,
                "stage": i.stage,
                "misses": i.misses,
            }
            for i in self.round_items
        ]

    def missed_items(self) -> list[Item]:
        return sorted((i for i in self.items if i.misses), key=lambda i: -i.misses)

    # -------------------------------------------------------------- questions

    def next_question(self) -> Question | None:
        if self.current is not None:
            return self.current
        if not self.queue:
            return None
        item = self.queue.pop(0)
        self.current = self._make_question(item)
        return self.current

    def _choose_side(self) -> str:
        if self.answer_with == ANSWER_BOTH:
            return self.rng.choice((ANSWER_FRONT, ANSWER_BACK))
        return ANSWER_FRONT if self.answer_with == ANSWER_FRONT else ANSWER_BACK

    def _choose_type(self, item: Item, answer: str) -> str:
        recognition = [t for t in self.qtypes if t in (MC, TF)]
        # Answers with no typeable text (e.g. an image) can't be graded when written.
        writable = WRITTEN in self.qtypes and bool(normalize(answer, self.grade_options))
        if item.stage >= FAMILIAR and writable:
            return WRITTEN
        if not recognition:
            return WRITTEN if writable else MC
        if len(recognition) == 1:
            return recognition[0]
        # Mostly multiple choice (it is the more informative of the two),
        # never the same recognition type twice in a row for a familiar item.
        if item.stage >= FAMILIAR and self._last_recognition:
            return TF if self._last_recognition == MC else MC
        return MC if self.rng.random() < 0.65 else TF

    def distractors(self, item: Item, side: str, k: int) -> list[str]:
        """Up to ``k`` wrong answers (HTML) drawn from other items, same side."""
        correct_norm = normalize(item.side(side), self.grade_options)
        target_len = len(strip_html(item.side(side)))
        seen = {correct_norm}
        pool: list[tuple[int, float, str]] = []
        for other in self.items:
            if other is item:
                continue
            text = other.side(side)
            norm = normalize(text, self.grade_options)
            if not norm or norm in seen:
                continue
            seen.add(norm)
            # Prefer answers of similar length so the right one doesn't stand out;
            # the random tiebreak keeps the choices varied between questions.
            pool.append((abs(len(strip_html(text)) - target_len), self.rng.random(), text))
        pool.sort()
        shortlist = [t for _, _, t in pool[: max(k * 3, k)]]
        self.rng.shuffle(shortlist)
        return shortlist[:k]

    def _make_question(self, item: Item) -> Question:
        side = self._choose_side()
        prompt_side = ANSWER_BACK if side == ANSWER_FRONT else ANSWER_FRONT
        qtype = self._choose_type(item, item.side(side))
        q = Question(
            item=item,
            qtype=qtype,
            answer_side=side,
            prompt=item.side(prompt_side),
            answer=item.side(side),
        )
        if qtype == MC:
            wrong = self.distractors(item, side, self.num_choices - 1)
            if not wrong:
                qtype = WRITTEN if WRITTEN in self.qtypes else TF
                q.qtype = qtype
            else:
                q.choices = wrong + [q.answer]
                self.rng.shuffle(q.choices)
                q.correct_index = q.choices.index(q.answer)
        if q.qtype == TF:
            wrong = self.distractors(item, side, 1)
            q.statement_true = not wrong or self.rng.random() < 0.5
            q.statement = q.answer if q.statement_true else wrong[0]
        if q.qtype in (MC, TF):
            self._last_recognition = q.qtype
        return q

    # ---------------------------------------------------------------- answers

    def submit(self, response) -> Result:
        """Grade a response to the current question.

        MC: index of the chosen option (int). TF: bool. Written: str.
        ``None`` means "I don't know" and is always wrong.
        """
        q = self.current
        if q is None:
            raise RuntimeError("No question is being asked.")
        if response is None:
            result = Result(False, q, response="")
        elif q.qtype == MC:
            result = Result(int(response) == q.correct_index, q)
        elif q.qtype == TF:
            result = Result(bool(response) == q.statement_true, q)
        else:
            text = str(response)
            g: Grade = grade_written(text, q.answer, self.grade_options)
            result = Result(g.correct, q, typo=g.typo, response=text, overridable=not g.correct)
        self._apply(result)
        return result

    def _apply(self, result: Result) -> None:
        item = result.question.item
        result.stage_before = item.stage
        item.seen = True
        self.total_answered += 1
        if result.correct:
            self.total_correct += 1
            item.correct += 1
            item.stage = min(MASTERED, item.stage + 1)
        else:
            item.misses += 1
            item.stage = NOT_STUDIED
            self.queue.append(item)
        self.current = None
        self.last_result = result

    def override_last(self) -> Result | None:
        """"I was right": turn the last wrong written answer into a correct one."""
        r = self.last_result
        if r is None or r.correct or not r.overridable:
            return None
        item = r.question.item
        if item in self.queue:
            # Remove the re-queued copy appended by _apply.
            idx = len(self.queue) - 1 - self.queue[::-1].index(item)
            self.queue.pop(idx)
        item.misses -= 1
        item.correct += 1
        item.stage = min(MASTERED, r.stage_before + 1)
        self.total_correct += 1
        r.correct = True
        r.overridable = False
        return r

    def restart(self, only_missed: bool = False) -> None:
        if only_missed:
            self.items = [i for i in self.items if i.misses]
        for i in self.items:
            i.stage = NOT_STUDIED
            i.seen = False
            i.misses = 0
            i.correct = 0
        self.rng.shuffle(self.items)
        self.round_number = 0
        self.round_items = []
        self.queue = []
        self.current = None
        self.last_result = None
        self.total_answered = 0
        self.total_correct = 0
