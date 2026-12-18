from sqlalchemy import select

from app.modules.tasks.models import ExamNumber, Task


def test_catalog_and_start(client, db, login):
    me = login()
    assert client.get("/exam/variants").status_code == 401
    assert client.get("/exam/variants", headers=me).json()["variants"] == []
    ids = set()
    for number in db.scalars(select(ExamNumber).where(ExamNumber.is_active)):
        if number.code == "19-21":
            task = next(t for t in number.tasks if t.source_label == "Демо 2027")
        else:
            task = Task(exam_number=number, statement="Условие", correct_answer="5",
                        source_label="КЕГЭ (kompege.ru) · Автор · Демоверсия 2027")
            db.add(task)
        db.flush()
        ids.add(task.id)
    db.commit()
    assert client.get("/exam/variants", headers=me).json() == {
        "duration_minutes": 235, "variants": ["Демоверсия 2027"]}
    url = "/exam/start"
    assert client.post(url, params={"variant": "Демоверсия 2026"}, headers=me).status_code == 409
    params = {"variant": "Демоверсия 2027"}
    exam = client.post(url, params=params, headers=me).json()
    assert exam["variant_title"] == "Демоверсия 2027"
    assert len(exam["items"]) == 27 and exam["max_score"] == 29
    assert {item["task_id"] for item in exam["items"]} == ids
    assert client.post(url, headers=me).json()["id"] == exam["id"]
    client.post(f"/exam/{exam['id']}/finish", headers=me)
    task.is_archived = True
    db.commit()
    assert client.get("/exam/variants", headers=me).json()["variants"] == []
    assert client.post(url, params=params, headers=me).status_code == 409
    assert client.get("/exam/history", headers=me).json()[0]["variant_title"] == "Демоверсия 2027"


def test_labels():
    from app.modules.exam.variants import title_for

    assert title_for("КЕГЭ · Апробация 14.05.26") == "Апробация 14.05.26"
    assert title_for("Основная волна 18.06.26") != title_for("Основная волна 19.06.26")
    assert title_for("Резерв 22.06.26") is None
