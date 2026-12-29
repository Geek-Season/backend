"""HTTP-адреса пробника. Всё — только для вошедших.

POST /exam/start                      — начать (или продолжить идущий)
GET  /exam/current                    — идущий пробник (null, если нет)
GET  /exam/history                    — завершённые пробники
GET  /exam/{id}                       — пробник; ответы и разбор — после завершения
PUT  /exam/{id}/answers/{позиция}     — сохранить ответ
POST /exam/{id}/finish                — завершить и получить результат
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from redis import Redis
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.redis import get_redis
from app.modules.auth.deps import get_current_user
from app.modules.auth.models import User
from app.modules.exam import service, variants
from app.core.config import settings
from app.modules.exam.models import ExamSession
from app.modules.pts.schemas import RankRead
from app.modules.tasks.answers import MAX_ANSWER_LENGTH
from app.modules.tasks.schemas import TaskFileRead

router = APIRouter(prefix="/exam", tags=["Пробник"])


# ---------- Схемы ----------

class ExamItem(BaseModel):
    position: int
    exam_number: str
    task_number: str | None = Field(
        default=None, description="Текущий код номера для ссылки на задачу; null — архивный номер"
    )
    title: str
    points: int
    task_id: int
    statement: str
    question: str | None = Field(default=None, description="Для 19, 20, 21: вопрос к общему условию игры")
    image_url: str | None
    images: list[TaskFileRead] = []
    attachments: list[TaskFileRead] = []
    answer: str | None
    # Только после завершения:
    is_correct: bool | None = None
    correct_answer: str | None = None
    explanation: str | None = None


class ReviewItem(BaseModel):
    position: int
    task_id: int
    code: str
    skipped: bool
    solved: bool = Field(description="Задача решена верно после завершения этого пробника")
    available: bool = Field(description="Задача и номер доступны для повторения")


class ExamView(BaseModel):
    review: list[ReviewItem] = Field(description="Ошибки и пропуски, до завершения список пуст")
    id: int
    variant_title: str | None
    started_at: datetime
    deadline_at: datetime
    finished_at: datetime | None
    server_now: datetime = Field(description="Время сервера — по нему сайт сверяет свой отсчёт")
    duration_minutes: int
    max_score: int
    primary_score: int | None
    test_score: int | None = Field(description="Тестовый балл по шкале Рособрнадзора 2026 (после завершения)")
    test_score_approximate: bool | None = Field(
        description="true — в варианте меньше 29 первичных баллов (в банке не все номера), балл приблизительный"
    )
    passed: bool | None = Field(description="Порог Рособрнадзора: 40 тестовых")
    university_passed: bool | None = Field(description="Порог для поступления в вуз: 46 тестовых")
    answered: int
    items: list[ExamItem]
    pts_delta: float | None = Field(default=None, description="Сколько PTS дал пробник (после завершения)")
    rank_up: RankRead | None = Field(default=None, description="Новый ранг — только в ответе на завершение")
    calibrated_now: bool = Field(default=False, description="Это был входной пробник: ранг появился")


class ExamHistoryItem(BaseModel):
    id: int
    variant_title: str | None
    started_at: datetime
    finished_at: datetime
    primary_score: int
    max_score: int
    test_score: int
    test_score_approximate: bool
    tasks_count: int
    review: list[ReviewItem]


class ExamAnswerIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    answer: str = Field(max_length=MAX_ANSWER_LENGTH, description="Пустая строка — стереть ответ", examples=["22"])


# ---------- Вспомогательное ----------

def _own_or_404(session_id: int, db: Session, r: Redis, user: User) -> ExamSession:
    session = service.get_for_user(db, r, session_id, user.id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пробник не найден")
    return session


# ---------- Адреса ----------

class ExamCatalog(BaseModel):
    duration_minutes: int
    variants: list[str]


@router.get("/variants", response_model=ExamCatalog)
def list_variants(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Только полные варианты из одного источника, без идентификаторов заданий."""
    return ExamCatalog(duration_minutes=settings.exam_duration_minutes, variants=list(variants.catalog(db)))


@router.post("/start", response_model=ExamView)
def start_exam(
    response: Response,
    variant: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    r: Redis = Depends(get_redis),
):
    """201 — создан новый пробник; 200 — уже идёт, возвращаем его же."""
    try:
        session, created = service.start(db, r, user.id, variant)
    except service.VariantUnavailable:
        raise HTTPException(status.HTTP_409_CONFLICT, "Готовый вариант недоступен") from None
    except service.NoTasks:
        raise HTTPException(status.HTTP_409_CONFLICT, "В банке нет задач для пробника") from None
    except service.AlreadyStarting:
        raise HTTPException(status.HTTP_409_CONFLICT, "Пробник уже создаётся — обновите страницу") from None
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return service.to_view(session)


@router.get("/current", response_model=ExamView | None)
def current_exam(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    r: Redis = Depends(get_redis),
):
    """Идущий пробник или null — «пробника нет» это нормальное состояние, а не ошибка."""
    session = service.get_active(db, r, user.id)
    return service.to_view(session) if session else None


@router.get("/history", response_model=list[ExamHistoryItem])
def exam_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sessions = service.history(db, user.id)
    review = service.review_by_exam(db, sessions)
    return [
        {
            "review": review[s.id],
            "id": s.id,
            "variant_title": s.variant_title,
            "started_at": s.started_at,
            "finished_at": s.finished_at,
            "primary_score": s.primary_score,
            "max_score": s.max_score,
            "test_score": service.test_score_fields(s)["test_score"],
            "test_score_approximate": service.test_score_fields(s)["test_score_approximate"],
            "tasks_count": len(s.answers),
        }
        for s in sessions
    ]


@router.get("/{session_id}", response_model=ExamView)
def get_exam(
    session_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    r: Redis = Depends(get_redis),
):
    return service.to_view(_own_or_404(session_id, db, r, user))


@router.put("/{session_id}/answers/{position}", response_model=ExamItem)
def save_answer(
    session_id: int,
    position: int,
    data: ExamAnswerIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    r: Redis = Depends(get_redis),
):
    session = _own_or_404(session_id, db, r, user)
    try:
        service.save_answer(db, r, session, position, data.answer)
    except service.ExamFinished:
        raise HTTPException(status.HTTP_409_CONFLICT, "Пробник уже завершён") from None
    except service.TimeIsUp:
        raise HTTPException(status.HTTP_409_CONFLICT, "Время вышло — пробник завершён") from None
    except service.NoSuchPosition:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "В варианте нет такой задачи") from None
    view = service.to_view(session)
    return next(item for item in view["items"] if item["position"] == position)


@router.post("/{session_id}/finish", response_model=ExamView)
def finish_exam(
    session_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    r: Redis = Depends(get_redis),
):
    session = _own_or_404(session_id, db, r, user)
    return service.to_view(service.finish(db, r, session))
