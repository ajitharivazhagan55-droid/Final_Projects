import pytest

from app import create_app
from app.config import TestConfig
from app.extensions import db
from app.models.user import Role, User


@pytest.fixture
def app(tmp_path):
    config = TestConfig()
    config.SQLALCHEMY_DATABASE_URI = "sqlite://"
    config.UPLOAD_FOLDER = tmp_path / "uploads"
    application = create_app(config)
    with application.app_context():
        db.create_all()
        analyst_role = Role(name="Analyst")
        reviewer_role = Role(name="Reviewer")
        admin_role = Role(name="Administrator")
        db.session.add_all([analyst_role, reviewer_role, admin_role])
        db.session.flush()

        analyst = User(
            username="analyst",
            email="analyst@example.test",
            role=analyst_role,
        )
        analyst.set_password("test-password")
        reviewer = User(
            username="reviewer",
            email="reviewer@example.test",
            role=reviewer_role,
        )
        reviewer.set_password("test-password")
        admin = User(
            username="admin",
            email="admin@example.test",
            role=admin_role,
        )
        admin.set_password("test-password")
        db.session.add_all([analyst, reviewer, admin])
        db.session.commit()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, username):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": "test-password"},
    )
    assert response.status_code == 200
    return response
