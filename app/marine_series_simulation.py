"""Select last known records from caller-provided simulated KMA observations."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.kma_schemas import BuoyObservation, SeaObservation, parse_time
from app.marine_observation import KST


class MarineSeriesInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_name: Literal["sea_observation", "buoy_observation"]
    station_id: int = Field(ge=1)
    query_at: AwareDatetime = Field(strict=False)
    records: list[SeaObservation | BuoyObservation] = Field(max_length=5000)

    @field_validator("query_at", mode="before")
    @classmethod
    def timestamp_is_text_or_datetime(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("timestamp must be an ISO 8601 string")
        return value

    @field_validator("query_at")
    @classmethod
    def normalize_timestamp(cls, value):
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_record_types(self):
        kind = SeaObservation if self.schema_name == "sea_observation" else BuoyObservation
        if any(not isinstance(record, kind) for record in self.records):
            raise ValueError("records must match the selected observation schema")
        return self


class MarineSeriesResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    status: Literal["available", "unavailable"]
    reason: str | None = None
    computed_at: datetime
    received_at: datetime
    inputs: MarineSeriesInput
    freshness: Literal["not_assessed"] = "not_assessed"
    refresh_interval_seconds: Literal[600] = 600
    observed_at: datetime | None = None
    age_seconds: float | None = None
    record: SeaObservation | BuoyObservation | None = None


def latest_simulated_observation(data: MarineSeriesInput, now: datetime) -> MarineSeriesResult:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must have a timezone")
    now = now.astimezone(timezone.utc)
    base = {"computed_at": now, "received_at": now, "inputs": data}
    eligible = []
    for record in data.records:
        station = record.STN_ID if isinstance(record, SeaObservation) else record.STN
        observed = parse_time(record.TM, "%Y%m%d%H%M", KST)
        if station == data.station_id and observed <= data.query_at:
            eligible.append((observed, record))
    if not eligible:
        return MarineSeriesResult(status="unavailable", reason="no_observation", **base)
    latest_at = max(observed for observed, _ in eligible)
    latest = [record for observed, record in eligible if observed == latest_at]
    if any(record != latest[0] for record in latest[1:]):
        return MarineSeriesResult(status="unavailable", reason="conflicting_observations", **base)
    return MarineSeriesResult(
        status="available",
        observed_at=latest_at,
        age_seconds=(data.query_at - latest_at).total_seconds(),
        record=latest[0],
        **base,
    )
