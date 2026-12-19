from datetime import UTC, datetime

import pytest

from app.modules.analytics.repository import Result
from app.modules.analytics.service import AnalyticsService, Mistakes, Skips
from app.modules.tasks.models import Task

URL = "/me/analytics/exams"


def test_access(client, login):
    assert client.get(URL).status_code == 401
    me = login()
    for params in ({"mode": "bad"}, {"count": 51}, {"limit": 0}):
        assert client.get(URL, params=params, headers=me).status_code == 422


def test_history_and_review(client, login, db):
    me = login()
    other = login(222)
    exam = client.post("/exam/start", headers=me).json()
    path = f"/exam/{exam['id']}"
    assert client.get(URL, headers=me).json()["exams"] == 0
    task_id = exam["items"][0]["task_id"]
    answer = db.get(Task, task_id).correct_answer
    client.put(f"{path}/answers/1", json={"answer": "999999987"}, headers=me)
    finished = client.post(f"{path}/finish", headers=me).json()
    report = client.get(URL, headers=me).json()
    assert report["lost"] == finished["max_score"] - finished["primary_score"]
    assert report["review"] == [{"task_id": task_id, "codes": [exam["items"][0]["exam_number"]]}]
    assert client.get(URL, headers=other).json()["history"] == []
    assert client.get(URL + "?mode=skips&limit=1", headers=me).json()["review"]
    for user in (other, me):
        assert client.post(f"/tasks/{task_id}/check", headers=user,
                           json={"answer": answer}).json()["is_correct"]
        updated = client.get(URL, headers=me).json()
        assert bool(updated["review"]) == (user == other)
        assert updated["lost"] == report["lost"]


def row(code, task=1, exam=2, **kwargs):
    fields = dict(points=1, correct=False, skipped=False, available=True)
    return Result(exam, datetime(2026, 1, exam, tzinfo=UTC), task, code, **(fields | kwargs))


def test_parts_and_limit():
    result = AnalyticsService(Mistakes()).report(
        [row("19", correct=True), row("20"), row("21"), row("26", 2)], 1)
    assert result.review[0].codes == ["20", "21"]
    assert len(result.review) == 1
    assert result.history[0].earned == 1


@pytest.mark.parametrize("strategy", [Mistakes, Skips])
def test_archive_and_latest(strategy):
    items = [row("1", correct=True), row("2", 2, available=False),
             row("1", exam=1), row("2", 2, exam=1, skipped=True, available=False)]
    report = AnalyticsService(strategy()).report(items)
    assert report.lost == 3
    assert not report.review
    assert [s.exam_id for s in report.history] == [1, 2]


def test_weight():
    items = [row("5"), row("26", 2, points=2), row("27", 3, points=2, skipped=True)]
    assert AnalyticsService(Mistakes()).report(items, 1).review[0].task_id == 2
    assert AnalyticsService(Skips()).report(items).review[0].task_id == 3
