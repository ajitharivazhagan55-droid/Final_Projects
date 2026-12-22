from app.extensions import db
from app.models.user import User


def test_login_accepts_email_and_inactive_sessions_are_rejected(client, app):
    response = client.post(
        "/api/auth/login",
        json={"email": "analyst@example.test", "password": "test-password"},
    )
    assert response.status_code == 200
    assert response.json["user"]["role"] == "Analyst"

    with app.app_context():
        analyst = User.query.filter_by(username="analyst").one()
        analyst.is_active = False
        db.session.commit()
    db.session.expire_all()

    assert client.get("/api/uploads").status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_inactive_user_cannot_login(client, app):
    with app.app_context():
        analyst = User.query.filter_by(username="analyst").one()
        analyst.is_active = False
        db.session.commit()
    db.session.expire_all()

    response = client.post(
        "/api/auth/login",
        json={"username": "analyst", "password": "test-password"},
    )
    assert response.status_code == 401
