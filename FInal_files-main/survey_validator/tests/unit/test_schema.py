from sqlalchemy import inspect, text

from app.extensions import db
from app.schema import upgrade_local_schema


def test_local_upgrade_adds_rating_engine_version_to_existing_schema(app):
    with app.app_context():
        db.drop_all()
        db.session.execute(text("CREATE TABLE rating_runs (id INTEGER PRIMARY KEY)"))
        db.session.execute(text(
            "CREATE TABLE historical_premiums (id INTEGER PRIMARY KEY)"
        ))
        db.session.commit()

        upgrade_local_schema()

        columns = {
            column["name"]
            for column in inspect(db.engine).get_columns("rating_runs")
        }
        assert "engine_version" in columns
        historical_columns = {
            column["name"]
            for column in inspect(db.engine).get_columns("historical_premiums")
        }
        assert "input_snapshot" in historical_columns

        db.drop_all()
        db.create_all()
