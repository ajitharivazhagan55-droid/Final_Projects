import pytest

from app.extensions import db
from app.models.survey import Scenario, SurveyUpload
from app.models.user import User
from app.rating.engine import run_rating
from tests.conftest import login


def test_simulator_cannot_be_labelled_as_actual():
    scenario = Scenario(scenario_code="S01", upload_id=1)
    with pytest.raises(ValueError, match="Supported rating modes"):
        run_rating(scenario, None, "ACTUAL_RATING_ENGINE")


def test_local_mock_rating_mode_is_distinct_and_labeled(app):
    with app.app_context():
        owner = User.query.filter_by(username="analyst").one()
        upload = SurveyUpload(name="synthetic.pdf", created_by_id=owner.id)
        db.session.add(upload)
        db.session.flush()
        scenario = Scenario(
            upload_id=upload.id,
            scenario_code="S01",
            driver_profile="clean",
            vehicle_year=2025,
            vehicle_type="sedan",
            limits="standard",
            deductible="500",
            discounts="none",
            tier="T1",
        )
        db.session.add(scenario)
        db.session.flush()

        run = run_rating(scenario, None, "MOCKED_RATING_ENGINE")

        assert run.engine_mode == "MOCKED_RATING_ENGINE"
        assert run.engine_version == "MOCK-1.0"
        assert run.config_version.engine_name == "Miranova Mock Rating Adapter"
        assert run.output_premium == 1000
        assert all("MOCKED" in trace.note for trace in run.traces)
        assert any(
            output.field_name == "label"
            and output.field_value.startswith("MOCKED —")
            for output in run.output_values
        )


def test_rating_api_uses_configured_mock_mode(app, client):
    with app.app_context():
        owner = User.query.filter_by(username="analyst").one()
        upload = SurveyUpload(name="synthetic.pdf", created_by_id=owner.id)
        db.session.add(upload)
        db.session.flush()
        scenario = Scenario(
            upload_id=upload.id,
            scenario_code="S01",
            driver_profile="clean",
            vehicle_year=2025,
            vehicle_type="sedan",
            limits="standard",
            deductible="500",
            discounts="none",
            tier="T1",
        )
        db.session.add(scenario)
        db.session.commit()
        scenario_id = scenario.id
        app.config["RATING_ENGINE_MODE"] = "MOCKED_RATING_ENGINE"

    login(client, "analyst")
    response = client.post(f"/api/scenarios/{scenario_id}/rate")

    assert response.status_code == 200
    assert response.json["rating_run"]["engine_mode"] == "MOCKED_RATING_ENGINE"
    assert response.json["rating_run"]["engine_name"] == "Miranova Mock Rating Adapter"
    assert response.json["label"].startswith("MOCKED —")
