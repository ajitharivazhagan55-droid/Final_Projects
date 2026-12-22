from app.extensions import db
from app.models.survey import SubmissionTemplate, SurveyUpload
from app.models.user import Role, User


def _login(client, username):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": "test-password"},
    )


def test_analysts_only_see_their_own_packets_and_reviewers_only_see_submitted(
    client, app
):
    with app.app_context():
        analyst_role = Role.query.filter_by(name="Analyst").one()
        owner = User.query.filter_by(username="analyst").one()
        other_analyst = User(
            username="other-analyst",
            email="other@example.test",
            role=analyst_role,
        )
        other_analyst.set_password("test-password")
        upload = SurveyUpload(name="owned-survey.pdf", created_by_id=owner.id)
        db.session.add_all([other_analyst, upload])
        db.session.flush()
        template = SubmissionTemplate(
            upload_id=upload.id,
            version="1",
            status="Ready for Review",
        )
        db.session.add(template)
        db.session.commit()
        upload_id = upload.id

    assert _login(client, "other-analyst").status_code == 200
    assert client.get("/api/reviews/queue").status_code == 403
    assert client.get("/api/uploads").json["uploads"] == []
    assert client.get("/api/submissions").json["submissions"] == []
    assert client.get(f"/api/uploads/{upload_id}").status_code == 404
    assert client.get(f"/api/historical/comparisons?upload_id={upload_id}").status_code == 404

    client.post("/api/auth/logout")
    assert _login(client, "reviewer").status_code == 200
    visible_uploads = client.get("/api/uploads").json["uploads"]
    assert [item["id"] for item in visible_uploads] == [upload_id]
    assert client.get(f"/api/uploads/{upload_id}").status_code == 200
    queue = client.get("/api/reviews/queue")
    assert queue.status_code == 200
    assert queue.json["stats"]["pending_reviews"] == 1
    assert queue.json["pending"][0]["survey"]["id"] == upload_id
    assert len(client.get("/api/submissions").json["submissions"]) == 1
    template_id = queue.json["pending"][0]["template_id"]

    correction = client.post(
        f"/api/templates/{template_id}/return-for-corrections",
        json={"reason": "Please verify the deductible against source evidence."},
    )
    assert correction.status_code == 200
    assert correction.json["template"]["status"] == "Correction Requested"

    client.post("/api/auth/logout")
    assert _login(client, "analyst").status_code == 200
    returned = client.get(f"/api/templates/{template_id}")
    assert returned.status_code == 200
    assert returned.json["template"]["correction_comment"] == (
        "Please verify the deductible against source evidence."
    )
    tracker = client.get("/api/submissions")
    assert tracker.status_code == 200
    assert tracker.json["submissions"][0]["status"] == "Correction Requested"


def test_admin_record_monitoring_is_restricted_and_live(client, app):
    with app.app_context():
        analyst = User.query.filter_by(username="analyst").one()
        upload = SurveyUpload(name="admin-visible.pdf", created_by_id=analyst.id)
        db.session.add(upload)
        db.session.commit()
        upload_id = upload.id

    assert _login(client, "analyst").status_code == 200
    assert client.get("/api/submissions/admin/records").status_code == 403
    client.post("/api/auth/logout")
    assert _login(client, "admin").status_code == 200
    records = client.get("/api/submissions/admin/records")
    assert records.status_code == 200
    assert any(record["survey"]["id"] == upload_id for record in records.json["records"])
    assert client.get("/api/admin/exceptions").status_code == 200
    assert client.get("/api/admin/audit?limit=20").status_code == 200
