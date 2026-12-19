"""Данные завершённых пробников. Ответы ученика и ключи в отчёт не передаются."""
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session


@dataclass(frozen=True, slots=True)
class Result:
    exam_id: int
    finished_at: datetime
    task_id: int
    code: str
    points: int
    correct: bool
    skipped: bool
    available: bool


# Ограничиваем число вариантов до соединения с позициями. Для старых вариантов
# без снимка номера используем ту же последовательность, что ExamAnswer.exam_code.
REPORT_SQL = text("""
    WITH recent AS (
        SELECT id, finished_at FROM exam_sessions
        WHERE user_id = :uid AND finished_at IS NOT NULL
        ORDER BY finished_at DESC, id DESC LIMIT :count
    )
    SELECT r.id AS exam_id, r.finished_at, a.task_id,
           COALESCE(a.number_code, p.number, n.code) AS code,
           a.points, a.is_correct AS correct,
           (a.answer IS NULL OR trim(a.answer) = '') AS skipped,
           (n.is_active AND NOT t.is_archived AND NOT EXISTS (
               SELECT 1 FROM attempts x
               WHERE x.user_id = :uid AND x.task_id = a.task_id
                 AND x.is_correct AND x.created_at > r.finished_at
           )) AS available
    FROM recent r
    JOIN exam_answers a ON a.session_id = r.id
    JOIN tasks t ON t.id = a.task_id
    JOIN exam_numbers n ON n.id = t.exam_number_id
    LEFT JOIN task_parts p ON p.id = a.part_id
    ORDER BY r.finished_at DESC, r.id DESC, a.position
""")


class ExamRepository:
    def __init__(self, db: Session):
        self.db = db

    def recent(self, user_id: int, count: int) -> Iterator[Result]:
        rows = self.db.execute(REPORT_SQL, {"uid": user_id, "count": count})
        for row in rows.mappings():
            yield Result(**row)
