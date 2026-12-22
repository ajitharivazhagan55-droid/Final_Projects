from sqlalchemy import inspect, text

from .extensions import db


def upgrade_local_schema() -> None:
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    with db.engine.begin() as connection:
        if "rating_runs" in tables:
            columns = {
                column["name"] for column in inspector.get_columns("rating_runs")
            }
            if "engine_version" not in columns:
                connection.execute(
                    text("ALTER TABLE rating_runs ADD COLUMN engine_version VARCHAR(50)")
                )
        if "historical_premiums" in tables:
            columns = {
                column["name"]
                for column in inspector.get_columns("historical_premiums")
            }
            if "input_snapshot" not in columns:
                connection.execute(
                    text("ALTER TABLE historical_premiums ADD COLUMN input_snapshot TEXT")
                )
