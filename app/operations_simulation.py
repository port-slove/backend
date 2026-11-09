"""Replay client-supplied, explicitly simulated operational records without side effects."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["create", "approve", "send", "accept", "reject", "complete"]
    occurred_at: AwareDatetime
    actor: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=2000)

    @field_validator("actor")
    @classmethod
    def validate_actor(cls, value: str) -> str:
        if not value.strip() or value != value.strip():
            raise ValueError("actor must be nonempty and trimmed")
        return value

    @field_validator("occurred_at")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        return value.astimezone(timezone.utc)


class OperationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: str = Field(min_length=1, max_length=200)
    vessel_id: str = Field(min_length=1, max_length=200)
    events: list[Event] = Field(min_length=1, max_length=100)

    @field_validator("record_id", "vessel_id")
    @classmethod
    def identifier(cls, value: str) -> str:
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def event_times_ordered(self):
        if any(a.occurred_at > b.occurred_at for a, b in zip(self.events, self.events[1:])):
            raise ValueError("events must be in chronological order")
        return self


class RecommendationInput(OperationInput):
    position_verified: bool

    @model_validator(mode="after")
    def validate_flow(self):
        actions = [event.action for event in self.events]
        if actions not in (
            ["create"],
            ["create", "approve"],
            ["create", "approve", "send"],
            ["create", "approve", "send", "accept"],
            ["create", "approve", "send", "reject"],
        ):
            raise ValueError("invalid recommendation transition")
        if len(actions) > 1 and not self.position_verified:
            raise ValueError("unverified position: approval and sending are held")
        return self


class IncidentInput(OperationInput):
    target: Literal["vts", "coast_guard"]
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason must be nonempty")
        return value

    @model_validator(mode="after")
    def validate_flow(self):
        if [event.action for event in self.events] not in (["create"], ["create", "complete"]):
            raise ValueError("invalid incident transition")
        return self


class OperationResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    storage: Literal["client_supplied_not_persisted"] = "client_supplied_not_persisted"
    external_transmission: Literal[False] = False
    computed_at: AwareDatetime
    status: Literal["draft", "approved", "pending", "accepted", "rejected", "requested", "completed"]
    input: RecommendationInput | IncidentInput


def simulate_operation(data: RecommendationInput | IncidentInput, now: datetime) -> OperationResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    if any(event.occurred_at > now for event in data.events):
        raise ValueError("event time cannot be in the future")
    status_map = (
        {
            "create": "draft",
            "approve": "approved",
            "send": "pending",
            "accept": "accepted",
            "reject": "rejected",
        }
        if isinstance(data, RecommendationInput)
        else {"create": "requested", "complete": "completed"}
    )
    return OperationResult(
        computed_at=now.astimezone(timezone.utc), status=status_map[data.events[-1].action], input=data
    )
