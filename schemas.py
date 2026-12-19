from datetime import datetime

from pydantic import BaseModel


class NumberReport(BaseModel):
    code: str
    correct: int
    wrong: int
    skipped: int
    lost_wrong: int
    lost_skipped: int
    lost: int


class ExamScore(BaseModel):
    exam_id: int
    finished_at: datetime
    earned: int
    maximum: int


class ReviewTask(BaseModel):
    task_id: int
    codes: list[str]


class Report(BaseModel):
    exams: int
    lost: int
    history: list[ExamScore]
    numbers: list[NumberReport]
    review: list[ReviewTask]
