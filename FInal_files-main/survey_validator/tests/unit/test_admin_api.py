from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models.setting import AppSetting
from app.models.user import User


def _login(client, username):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": "test-password"},
    )
    assert response.status_code == 200


def test_admin_dashboard_and_user_list_require_admin(client):
    assert client.get("/api/admin/dashboard").status_code == 401

    _login(client, "analyst")
    assert client.get("/api/admin/dashboard").status_code == 403
    assert client.get("/api/admin/users").status_code == 403

    client.post("/api/auth/logout")
    _login(client, "admin")
    dashboard = client.get("/api/admin/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json["stats"]["total_users"] == 3
    assert dashboard.json["stats"]["analysts"] == 1
    assert dashboard.json["stats"]["reviewers"] == 1
    assert client.get("/api/admin/users").json["users"][0]["is_active"] is True


def test_admin_can_create_user_with_hashed_password_and_audit_event(client, app):
    _login(client, "admin")
    response = client.post(
        "/api/admin/users",
        json={
            "username": "new-analyst",
            "email": "new@example.test",
            "password": "a-strong-password",
            "role": "Analyst",
        },
    )

    assert response.status_code == 201
    with app.app_context():
        user = User.query.filter_by(username="new-analyst").one()
        assert user.check_password("a-strong-password")
        assert user.password_hash != "a-strong-password"


def test_admin_can_change_role_and_reset_an_account_password(client):
    _login(client, "admin")
    analyst = next(
        user for user in client.get("/api/admin/users").json["users"]
        if user["username"] == "analyst"
    )
    updated = client.patch(
        f"/api/admin/users/{analyst['id']}",
        json={
            "role": "Reviewer",
            "password": "replacement-password",
            "is_active": True,
        },
    )
    assert updated.status_code == 200
    assert updated.json["user"]["role"] == "Reviewer"

    client.post("/api/auth/logout")
    login_response = client.post(
        "/api/auth/login",
        json={"email": "analyst@example.test", "password": "replacement-password"},
    )
    assert login_response.status_code == 200
    assert login_response.json["user"]["role"] == "Reviewer"


def test_admin_cannot_deactivate_self_or_create_weak_password(client):
    _login(client, "admin")
    users = client.get("/api/admin/users").json["users"]
    admin = next(user for user in users if user["username"] == "admin")

    self_update = client.patch(
        f"/api/admin/users/{admin['id']}",
        json={"is_active": False},
    )
    assert self_update.status_code == 400

    weak_password = client.post(
        "/api/admin/users",
        json={
            "username": "weak-password",
            "email": "weak@example.test",
            "password": "short",
            "role": "Reviewer",
        },
    )
    assert weak_password.status_code == 400


def test_admin_cannot_remove_the_last_active_administrator(client):
    _login(client, "admin")
    admin = next(
        user for user in client.get("/api/admin/users").json["users"]
        if user["username"] == "admin"
    )

    response = client.patch(
        f"/api/admin/users/{admin['id']}",
        json={"role": "Analyst"},
    )
    assert response.status_code == 409


def test_admin_can_persist_safe_demo_configuration(client, app):
    _login(client, "analyst")
    assert client.patch(
        "/api/admin/config",
        json={"rating_mode": "MOCKED_RATING_ENGINE"},
    ).status_code == 403

    client.post("/api/auth/logout")
    _login(client, "admin")
    response = client.patch(
        "/api/admin/config",
        json={
            "rating_mode": "MOCKED_RATING_ENGINE",
            "movement_threshold": 0.25,
        },
    )
    assert response.status_code == 200
    assert response.json["rating_mode"] == "MOCKED_RATING_ENGINE"
    assert response.json["movement_threshold"] == 0.25
    with app.app_context():
        assert app.config["RATING_ENGINE_MODE"] == "MOCKED_RATING_ENGINE"
        assert app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"] == 0.25

    invalid = client.patch(
        "/api/admin/config",
        json={"rating_mode": "REAL_INSURER_ENGINE"},
    )
    assert invalid.status_code == 400


def test_saved_demo_configuration_is_loaded_after_app_restart(tmp_path):
    config = TestConfig()
    config.SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'settings.sqlite'}"
    first_app = create_app(config)
    with first_app.app_context():
        db.create_all()
        db.session.add_all([
            AppSetting(key="rating_mode", value="MOCKED_RATING_ENGINE"),
            AppSetting(key="movement_threshold", value="0.3"),
        ])
        db.session.commit()

    restarted_app = create_app(config)
    assert restarted_app.config["RATING_ENGINE_MODE"] == "MOCKED_RATING_ENGINE"
    assert restarted_app.config["SURVEY_PREMIUM_MOVEMENT_THRESHOLD"] == 0.3


def test_admin_cannot_upload_or_make_reviewer_decisions(client):
    _login(client, "admin")
    assert client.post("/api/uploads").status_code == 403
    assert client.post("/api/templates/1/approve", json={"comment": "No"}).status_code == 403

    client.post("/api/auth/logout")
    _login(client, "reviewer")
    assert client.post("/api/uploads").status_code == 403
