"""KMA marine observation adapter; errors never expose the request URL or key."""

from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
from typing import Callable
from urllib.parse import urlencode

from app.marine_collection import CollectionError
from app.marine_observation import KST, MarineObservation, normalize_kma_observation

HOST = "apihub.kma.go.kr"
PATH = "/api/typ01/url/sea_obs.php"
MAX_RESPONSE_BYTES = 1_000_000
REQUIRED_FIELDS = {"STN_ID", "TM", "WH", "WD", "WS"}


def decode_observation(text: str, station_id: str, received_at: datetime) -> MarineObservation:
    """Decode a labelled whitespace table, failing closed on unknown formats.

    The supplier's live response layout and missing-value codes remain unverified;
    negative or malformed measurements therefore fail rather than become values.
    """
    header = None
    for line in text.splitlines():
        fields = line.lstrip("# ").split()
        if REQUIRED_FIELDS.issubset(fields):
            if len(set(fields)) != len(fields):
                raise CollectionError("invalid provider header")
            header = fields
            continue
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if header is None or len(fields) != len(header):
            raise CollectionError("unrecognized provider response")
        record = dict(zip(header, fields))
        if record["STN_ID"] != station_id:
            continue
        try:
            observed_at = datetime.strptime(record["TM"], "%Y%m%d%H%M").replace(tzinfo=KST)
            return normalize_kma_observation(
                station_id=station_id,
                observed_at_kst=observed_at,
                received_at=received_at,
                wind_direction_deg=float(record["WD"]),
                wind_speed_mps=float(record["WS"]),
                significant_wave_height_m=float(record["WH"]),
            )
        except (ValueError, OverflowError) as exc:
            raise CollectionError("invalid provider observation") from exc
    raise CollectionError("no observation for station")


def fetch_observation(
    station_id: str,
    api_key: str,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
) -> MarineObservation:
    """Fetch one configured station; the credential is never included in errors."""
    if not station_id.isascii() or not station_id.isdecimal() or not api_key.strip():
        raise CollectionError("invalid provider configuration")
    query = urlencode({"stn": station_id, "help": "1", "authKey": api_key})
    connection = None
    try:
        connection = HTTPSConnection(HOST, timeout=10)
        connection.request("GET", f"{PATH}?{query}")
        response = connection.getresponse()
        if response.status != 200:
            raise CollectionError("provider request failed")
        payload = response.read(MAX_RESPONSE_BYTES + 1)
        if len(payload) > MAX_RESPONSE_BYTES:
            raise CollectionError("provider response too large")
        text = payload.decode("utf-8")
    except (HTTPException, TimeoutError, UnicodeError, OSError):
        raise CollectionError("provider request failed") from None
    finally:
        if connection is not None:
            connection.close()
    return decode_observation(text, station_id, clock())
