from app.extensions import db
from app.models.survey import AuditEvent, Document, RatingRun, Scenario, SurveyUpload
from app.models.user import Role, User


def _login(client, username):
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": "test-password"},
    )


def test_analyst_dashboard_shows_only_owned_workflow_data(client, app):
    with app.app_context():
        analyst = User.query.filter_by(username="analyst").one()
        analyst_role = Role.query.filter_by(name="Analyst").one()
        other_analyst = User(
            username="other-analyst",
            email="other@example.test",
            role=analyst_role,
        )
        other_analyst.set_password("test-password")
        db.session.add(other_analyst)
        db.session.flush()
        owned_upload = SurveyUpload(
            name="owned-survey.pdf",
            status="Extracted",
            created_by_id=analyst.id,
        )
        owned_upload.documents.append(Document(
            filename="owned-survey.pdf",
            file_type="pdf",
            status="Extracted",
            storage_path="owned-survey.pdf",
        ))
        scenario = Scenario(scenario_code="S01")
        owned_upload.scenarios.append(scenario)
        scenario.rating_runs.append(RatingRun(status="Completed"))
        other_upload = SurveyUpload(
            name="other-survey.pdf",
            created_by_id=other_analyst.id,
        )
        db.session.add_all([owned_upload, other_upload])
        db.session.flush()
        db.session.add(AuditEvent(
            entity_type="SurveyUpload",
            entity_id=owned_upload.id,
            action="extraction_completed",
            actor_id=analyst.id,
            detail="Synthetic document extracted",
        ))
        db.session.add(AuditEvent(
            entity_type="SurveyUpload",
            entity_id=other_upload.id,
            action="other_analyst_activity",
            actor_id=other_analyst.id,
            detail="Must not be visible",
        ))
        db.session.commit()

    assert client.get("/api/submissions/dashboard").status_code == 401
    assert _login(client, "reviewer").status_code == 200
    assert client.get("/api/submissions/dashboard").status_code == 403

    client.post("/api/auth/logout")
    assert _login(client, "analyst").status_code == 200
    response = client.get("/api/submissions/dashboard")

    assert response.status_code == 200
    assert response.json["stats"] == {
        "survey_packets": 1,
        "documents_uploaded": 1,
        "documents_processed": 1,
        "scenarios_identified": 1,
        "successfully_rated_scenarios": 1,
        "open_exceptions": 0,
        "pending_approvals": 0,
        "processing_status": "Extracted",
    }
    assert [event["action"] for event in response.json["recent_activity"]] == [
        "extraction_completed",
    ]
