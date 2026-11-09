"""Render caller-supplied simulation berth intervals as a time-window snapshot."""

from datetime import datetime, time, timedelta, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

KST = timezone(timedelta(hours=9))


class TimelineSegment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    segment_id: str = Field(min_length=1)
    berth_id: str = Field(min_length=1)
    ship_id: str = Field(min_length=1)
    kind: Literal["loading", "scheduled", "waiting"]
    starts_at: AwareDatetime = Field(strict=False)
    ends_at: AwareDatetime = Field(strict=False)

    @field_validator("starts_at", "ends_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("starts_at", "ends_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @field_validator("segment_id", "berth_id", "ship_id")
    @classmethod
    def identifier_is_trimmed(cls, value):
        if not value.strip() or value != value.strip():
            raise ValueError("identifier must be nonempty and trimmed")
        return value

    @model_validator(mode="after")
    def ordered_interval(self):
        if self.starts_at >= self.ends_at:
            raise ValueError("starts_at must be before ends_at")
        return self


class TimelineInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    observed_at: AwareDatetime = Field(strict=False)
    received_at: AwareDatetime = Field(strict=False)
    view: Literal["today", "12h", "48h"]
    segments: list[TimelineSegment] = Field(max_length=500)

    @field_validator("observed_at", "received_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("observed_at", "received_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_snapshot(self):
        if self.observed_at > self.received_at:
            raise ValueError("observed_at must not be after received_at")
        ids = [segment.segment_id for segment in self.segments]
        if len(ids) != len(set(ids)):
            raise ValueError("segment IDs must be unique")
        return self


class TimelineItem(BaseModel):
    segment: TimelineSegment
    visible_starts_at: datetime
    visible_ends_at: datetime


class TimelineConflict(BaseModel):
    berth_id: str
    segment_ids: tuple[str, str]


class TimelineResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    inputs: TimelineInput
    window_starts_at: datetime | None = None
    window_ends_at: datetime | None = None
    items: list[TimelineItem] = Field(default_factory=list)
    conflicts: list[TimelineConflict] = Field(default_factory=list)


def build_timeline(data: TimelineInput, now: datetime) -> TimelineResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "inputs": data}
    if data.received_at > now:
        return TimelineResult(status="unavailable", reason="received_in_future", **base)
    if data.view == "today":
        start = datetime.combine(now.astimezone(KST).date(), time.min, tzinfo=KST).astimezone(timezone.utc)
        end = start + timedelta(days=1)
    else:
        start = now
        end = start + timedelta(hours=12 if data.view == "12h" else 48)
    items = []
    for segment in data.segments:
        segment_start = segment.starts_at.astimezone(timezone.utc)
        segment_end = segment.ends_at.astimezone(timezone.utc)
        if segment_start < end and segment_end > start:
            items.append(
                TimelineItem(
                    segment=segment,
                    visible_starts_at=max(start, segment_start),
                    visible_ends_at=min(end, segment_end),
                )
            )
    items.sort(key=lambda item: (item.segment.berth_id, item.visible_starts_at, item.segment.segment_id))
    conflicts = []
    occupying = [item for item in items if item.segment.kind != "waiting"]
    for index, left in enumerate(occupying):
        for right in occupying[index + 1 :]:
            if left.segment.berth_id != right.segment.berth_id:
                break
            if right.visible_starts_at >= left.visible_ends_at:
                break
            conflicts.append(
                TimelineConflict(
                    berth_id=left.segment.berth_id,
                    segment_ids=(left.segment.segment_id, right.segment.segment_id),
                )
            )
    return TimelineResult(
        status="available",
        window_starts_at=start,
        window_ends_at=end,
        items=items,
        conflicts=conflicts,
        **base,
    )
