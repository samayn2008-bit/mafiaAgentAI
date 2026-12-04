"""Recipient-specific event views. Inspector data is never delivered through this API."""
from app.schemas.events import GameEvent


def visible_events(events: list[GameEvent], agent_id: str | None = None) -> list[GameEvent]:
    # Copies prevent consumers from changing nested canonical event payloads.
    return [e.model_copy(deep=True) for e in events if e.visibility == "public" or
            (agent_id is not None and e.visibility == "private" and agent_id in e.audience)]
