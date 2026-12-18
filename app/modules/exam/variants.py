"""Полные варианты из одного источника. Никаких подстановок из других волн."""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.tasks.models import ExamNumber, Task, TaskPart

CODES = [str(n) for n in range(1, 19)] + ["19-21"] + [str(n) for n in range(22, 28)]
LABEL = re.compile(r"(?:^|·)\s*(демоверсия|демо|апробация|основная волна)\s+(.+)$", re.I)


def title_for(label: str) -> str | None:
    match = LABEL.search(" ".join(label.split()))
    if not match:
        return None
    kind, date = match.groups()
    kind = "Демоверсия" if kind.lower().startswith("демо") else kind.capitalize()
    return f"{kind} {date}"


def catalog(db: Session) -> dict[str, list[int]]:
    parts = {}
    for task_id, number in db.execute(select(TaskPart.task_id, TaskPart.number)):
        parts.setdefault(task_id, set()).add(number)
    groups = {}
    rows = db.execute(
        select(Task.id, Task.source_label, ExamNumber.code)
        .join(ExamNumber)
        .where(Task.is_archived.is_(False), ExamNumber.is_active.is_(True), Task.source_label.is_not(None))
        .order_by(Task.id)
    )
    for task_id, label, code in rows:
        title = title_for(label)
        if not title or len(title) > 100:
            continue
        required = {"19", "20", "21"} if code == "19-21" else set()
        if parts.get(task_id, set()) != required:
            continue
        # При дублях первый импорт остаётся стабильным при пополнении банка.
        groups.setdefault(title, {}).setdefault(code, task_id)
    return {
        title: [tasks[code] for code in CODES]
        for title, tasks in sorted(groups.items(), reverse=True)
        if all(code in tasks for code in CODES)
    }
