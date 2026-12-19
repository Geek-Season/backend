from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.auth.deps import get_current_user
from app.modules.auth.models import User
from .repository import ExamRepository
from .service import AnalyticsService, Mistakes, Skips
from .schemas import Report

router = APIRouter(prefix="/me/analytics", tags=["Аналитика"])


@router.get("/exams", response_model=Report)
def exam_analytics(
    mode: Literal["mistakes", "skips"] = "mistakes",
    count: int = Query(5, ge=1, le=50),
    limit: int = Query(5, ge=1, le=20),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Потерянные первичные баллы и задачи на повторение по завершённым пробникам."""
    strategy = Mistakes() if mode == "mistakes" else Skips()
    rows = ExamRepository(db).recent(user.id, count)
    return AnalyticsService(strategy).report(rows, limit)
