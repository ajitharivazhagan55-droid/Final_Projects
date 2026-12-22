from ..extensions import db
from ..models.survey import AuditEvent


def record_event(entity_type: str, entity_id: int, action: str, actor_id: int | None, detail: str = ""):
    event = AuditEvent(
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor_id=actor_id,
        detail=detail,
    )
    db.session.add(event)
    db.session.flush()
    return event
