"""Offline input contracts based on the supplied KMA field descriptions."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.marine_observation import KST

Direction = Annotated[float, Field(ge=0, le=360, allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


def parse_time(value: str, fmt: str, zone: timezone) -> datetime:
    try:
        parsed = datetime.strptime(value, fmt)
    except ValueError:
        raise ValueError("Invalid observation or forecast time") from None
    if parsed.strftime(fmt) != value:
        raise ValueError("Invalid observation or forecast time")
    return parsed.replace(tzinfo=zone).astimezone(timezone.utc)


class SeaObservation(InputModel):
    TP: str
    STN_ID: int = Field(ge=1)
    STN_KO: str = Field(min_length=1)
    TM: str
    WH: NonNegative | None
    WD: Direction | None
    WS: NonNegative | None
    WS_GST: NonNegative | None = None
    TW: float | None = None
    TA: float | None = None
    PA: NonNegative | None = None
    HM: Annotated[float, Field(ge=0, le=100)] | None = None

    @field_validator("TM")
    @classmethod
    def validate_time(cls, value: str) -> str:
        parse_time(value, "%Y%m%d%H%M", KST)
        return value


class BuoyObservation(InputModel):
    TM: str
    STN: int = Field(ge=1)
    WD1: Direction | None = None
    WD2: Direction | None = None
    WS1: NonNegative | None = None
    WS2: NonNegative | None = None
    WS1_GST: NonNegative | None = None
    WS2_GST: NonNegative | None = None
    PA: NonNegative | None = None
    HM: Annotated[float, Field(ge=0, le=100)] | None = None
    TA: float | None = None
    TW: float | None = None
    WH_MAX: NonNegative | None = None
    WH_SIG: NonNegative | None = None
    WH_AVE: NonNegative | None = None
    WP: NonNegative | None = None
    WO: Direction | None = None

    @field_validator("TM")
    @classmethod
    def validate_time(cls, value: str) -> str:
        parse_time(value, "%Y%m%d%H%M", KST)
        return value


class SeaForecast(InputModel):
    regId: str = Field(min_length=1)
    tmFc: str = Field(min_length=1)
    numEf: str | int
    wd1: str | None = None
    wdTnd: str | None = None
    wd2: str | None = None
    ws1: NonNegative | None = None
    ws2: NonNegative | None = None
    wh1: NonNegative | None = None
    wh2: NonNegative | None = None
    wf: str | None = None
    wfCd: str | None = None
    rnYn: str | None = None


class SeaForecastPage(InputModel):
    """Simulation envelope preserving the supplied metadata and decoded items."""

    resultCode: str | int
    resultMsg: str
    numOfRows: int = Field(ge=1)
    pageNo: int = Field(ge=1)
    totalCount: int = Field(ge=0)
    dataType: Literal["JSON", "XML"]
    items: list[SeaForecast]

    @model_validator(mode="after")
    def validate_counts(self):
        if len(self.items) > self.numOfRows or len(self.items) > self.totalCount:
            raise ValueError("item count exceeds page size or total count")
        return self


class SmallZoneForecast(InputModel):
    tma_fc: str
    tma_ef: str
    Lzone: int = Field(ge=1)
    Szone: int = Field(ge=1, le=9)
    lat_lb: Latitude
    lon_lb: Longitude
    lat_lt: Latitude
    lon_lt: Longitude
    lat_rt: Latitude
    lon_rt: Longitude
    lat_rb: Latitude
    lon_rb: Longitude
    wh_sig: NonNegative | None = None
    wvprd_max: NonNegative | None = None
    wvdr: Direction | None = None
    ws: NonNegative | None = None
    wd: Direction | None = None
    vs: NonNegative | None = None
    rain: NonNegative | None = None
    tw: float | None = None
    swell: str | int | float | None = None

    @field_validator("tma_fc", "tma_ef")
    @classmethod
    def validate_time(cls, value: str) -> str:
        parse_time(value, "%Y%m%d%H", timezone.utc)
        return value

    @model_validator(mode="after")
    def validate_horizon(self):
        issued = parse_time(self.tma_fc, "%Y%m%d%H", timezone.utc)
        valid = parse_time(self.tma_ef, "%Y%m%d%H", timezone.utc)
        lead = valid - issued
        if lead < timedelta(0) or lead > timedelta(hours=75) or lead % timedelta(hours=3):
            raise ValueError("Forecast time must be within 75 hours in 3-hour steps")
        return self


class SimulationResult(BaseModel):
    source_mode: Literal["simulation"] = "simulation"
    data_kind: Literal["observation", "forecast"]
    schema_name: Literal["sea_observation", "buoy_observation", "sea_forecast", "small_zone_forecast"]
    observed_at: datetime | None = None
    forecast_issued_at: datetime | None = None
    forecast_valid_at: datetime | None = None
    data: dict
