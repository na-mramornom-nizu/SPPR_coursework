"""Synchronous domain events. Recording is part of the caller's transaction."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class ScenarioChanged:
    owner_id: int
    scenario_id: int
    action: str


@dataclass(frozen=True)
class CalculationCompleted:
    owner_id: int
    calculation_id: int
    status: str
    eligible_count: int


def record_event(event):
    from .models import AuditEvent

    payload = asdict(event)
    owner_id = payload.pop("owner_id")
    AuditEvent.objects.create(owner_id=owner_id, event_type=type(event).__name__, payload=payload)


HANDLERS = {
    ScenarioChanged: [record_event],
    CalculationCompleted: [record_event],
}


def dispatch(event):
    for handler in HANDLERS.get(type(event), []):
        handler(event)
