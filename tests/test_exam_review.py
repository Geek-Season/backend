from app.modules.tasks.models import Task


def test_review_progress(client, login, db):
    me, other = login(), login(222)
    exam = client.post("/exam/start", headers=me).json()
    assert exam["review"] == []
    path = f"/exam/{exam['id']}"
    task_id = exam["items"][0]["task_id"]
    answer = db.get(Task, task_id).correct_answer

    def solve(headers):
        assert client.post(f"/tasks/{task_id}/check", headers=headers,
                           json={"answer": answer}).json()["is_correct"]

    solve(me)
    client.put(f"{path}/answers/1", json={"answer": "999999987"}, headers=me)
    finished = client.post(f"{path}/finish", headers=me).json()
    review = finished["review"]
    assert len(review) == len(exam["items"])
    assert not review[0]["skipped"] and review[1]["skipped"]
    assert not review[0]["solved"]
    assert client.get(path, headers=other).status_code == 404
    solve(other)
    assert client.get("/exam/history", headers=me).json()[0]["review"] == review
    solve(me)
    updated = client.get(path, headers=me).json()
    assert updated["primary_score"] == finished["primary_score"]
    assert updated["items"] == finished["items"]
    assert updated["review"][0]["solved"]
    assert client.get("/exam/history", headers=me).json()[0]["review"] == updated["review"]
    db.get(Task, review[1]["task_id"]).is_archived = True
    db.commit()
    assert not client.get(path, headers=me).json()["review"][1]["available"]
