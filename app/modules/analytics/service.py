"""Сводка и подбор заданий выполняются без дополнительных запросов к БД."""
from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import groupby
from operator import attrgetter

from .repository import Result
from .schemas import ExamScore, NumberReport, Report, ReviewTask


@dataclass
class Losses:
    count: int = 0
    points: int = 0
    tasks: list[int] = field(default_factory=list)

    def add(self, result: Result, latest: bool) -> None:
        self.count += 1
        self.points += result.points
        if latest and result.available:
            self.tasks.append(result.task_id)


@dataclass
class NumberStats:
    code: str
    correct: int = 0
    mistakes: Losses = field(default_factory=Losses)
    skips: Losses = field(default_factory=Losses)
    _seen: set[int] = field(default_factory=set)

    def record(self, result: Result) -> None:
        # В историю входят все ответы, в подборку — только последний по паре
        # (номер, задача). Для 19–21 номера разные при общем task_id.
        latest = result.task_id not in self._seen
        self._seen.add(result.task_id)
        if result.correct:
            self.correct += 1
        elif result.skipped:
            self.skips.add(result, latest)
        else:
            self.mistakes.add(result, latest)

    def summary(self) -> NumberReport:
        return NumberReport(
            code=self.code, correct=self.correct,
            wrong=self.mistakes.count, skipped=self.skips.count,
            lost_wrong=self.mistakes.points, lost_skipped=self.skips.points,
            lost=self.mistakes.points + self.skips.points,
        )


class ReviewStrategy(ABC):
    @abstractmethod
    def losses(self, stats: NumberStats) -> Losses:
        """Какие потери определяют приоритет и состав тренировки."""

    def select(self, numbers: Iterable[NumberStats], limit: int) -> list[ReviewTask]:
        ranked = sorted(numbers, key=lambda n: self.losses(n).points, reverse=True)
        selected: dict[int, ReviewTask] = {}
        for number in ranked:
            for task_id in self.losses(number).tasks:
                if task_id in selected:
                    selected[task_id].codes.append(number.code)
                elif len(selected) < limit:
                    selected[task_id] = ReviewTask(task_id=task_id, codes=[number.code])
        return list(selected.values())


class Mistakes(ReviewStrategy):
    def losses(self, stats: NumberStats) -> Losses:
        return stats.mistakes


class Skips(ReviewStrategy):
    def losses(self, stats: NumberStats) -> Losses:
        return stats.skips


class AnalyticsService:
    def __init__(self, strategy: ReviewStrategy):
        self.strategy = strategy

    def report(self, rows: Iterable[Result], limit: int = 5) -> Report:
        """Вход упорядочен от новых пробников к старым, график — наоборот."""
        groups: dict[str, NumberStats] = {}
        history = []
        for exam_id, items in groupby(rows, key=attrgetter("exam_id")):
            answers = list(items)
            history.append(ExamScore(
                exam_id=exam_id, finished_at=answers[0].finished_at,
                earned=sum(a.points for a in answers if a.correct),
                maximum=sum(a.points for a in answers),
            ))
            for answer in answers:
                if answer.code not in groups:
                    groups[answer.code] = NumberStats(answer.code)
                groups[answer.code].record(answer)

        numbers = [group.summary() for group in groups.values()]
        numbers.sort(key=attrgetter("lost"), reverse=True)
        return Report(
            exams=len(history), lost=sum(n.lost for n in numbers),
            history=history[::-1], numbers=numbers,
            review=self.strategy.select(groups.values(), limit),
        )
