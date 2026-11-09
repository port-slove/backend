"""Offline AIS PositionReport input and basic coordinate classification."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

FiniteNumber = Annotated[float, Field(allow_inf_nan=False)]


class PositionReport(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True, allow_inf_nan=False)

    UserID: int = Field(ge=1, le=999999999)
    Valid: bool
    Latitude: FiniteNumber
    Longitude: FiniteNumber
    Sog: FiniteNumber
    Cog: FiniteNumber
    Timestamp: int = Field(ge=0, le=63)


class Message(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    PositionReport: PositionReport


class AisStreamPosition(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)

    MessageType: Literal["PositionReport"]
    MetaData: dict
    Message: Message


class AisSimulationResult(BaseModel):
    source: Literal["aisstream_position_report"] = "aisstream_position_report"
    source_mode: Literal["simulation"] = "simulation"
    received_at: datetime
    observed_at: None = None
    position_status: Literal["invalid", "unverified"]
    reason_codes: list[str]
    recommendation_status: Literal["held"] = "held"
    berth_assignment_status: Literal["held"] = "held"
    raw: AisStreamPosition


def inspect_position(report: AisStreamPosition, received_at: datetime) -> AisSimulationResult:
    if received_at.tzinfo is None or received_at.utcoffset() is None:
        raise ValueError("received_at must have a timezone")
    pos = report.Message.PositionReport
    reasons: list[str] = []
    if pos.Latitude == 91 or pos.Longitude == 181:
        reasons.append("position_unavailable")
    if (not -90 <= pos.Latitude <= 90 and pos.Latitude != 91) or (
        not -180 <= pos.Longitude <= 180 and pos.Longitude != 181
    ):
        reasons.append("position_out_of_range")
    if not pos.Valid:
        reasons.append("provider_marked_invalid")
    if not reasons:
        reasons.append("position_not_independently_verified")
    return AisSimulationResult(
        received_at=received_at.astimezone(timezone.utc),
        position_status="unverified" if reasons == ["position_not_independently_verified"] else "invalid",
        reason_codes=reasons,
        raw=report,
    )
