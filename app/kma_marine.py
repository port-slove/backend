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
# 응답은 EUC-KR(CP949)이며 쉼표로 구분된다.
RESPONSE_ENCODING = "cp949"
# 응답 헤더 설명의 TP 코드: B 부이, C 파고부이, D 표준부이, L 등표, N 해양기상관측, F 기상, G 파랑, J 등대.
PROVIDER_TYPES = frozenset({"B", "C", "D", "L", "N", "F", "G", "J"})
# 열 순서: TP, TM(KST), STN_ID, STN_KO, LON, LAT, WH, WD, WS, WS_GST, TW, TA, PA, HM
FIELD_COUNT = 14
TM_INDEX, STN_INDEX, WH_INDEX, WD_INDEX, WS_INDEX = 1, 2, 6, 7, 8


def _optional_number(text: str) -> float | None:
    """Empty fields mean the provider has no value; anything else must parse as a number."""
    return None if text == "" else float(text)


def decode_observation(text: str, station_id: str, received_at: datetime) -> MarineObservation:
    """Decode the comma-separated KMA sea observation table for one station.

    Comment lines (starting with '#') are skipped. Unknown row shapes fail closed.
    Empty measurement fields become None; negative or non-finite values are rejected
    by normalize_kma_observation.
    """
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        fields = [part.strip() for part in stripped.split(",")]
        if len(fields) < FIELD_COUNT or fields[0] not in PROVIDER_TYPES:
            raise CollectionError("unrecognized provider response")
        if fields[STN_INDEX] != station_id:
            continue
        try:
            observed_at = datetime.strptime(fields[TM_INDEX], "%Y%m%d%H%M").replace(tzinfo=KST)
            return normalize_kma_observation(
                station_id=station_id,
                observed_at_kst=observed_at,
                received_at=received_at,
                wind_direction_deg=_optional_number(fields[WD_INDEX]),
                wind_speed_mps=_optional_number(fields[WS_INDEX]),
                significant_wave_height_m=_optional_number(fields[WH_INDEX]),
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
        text = payload.decode(RESPONSE_ENCODING)
    except (HTTPException, TimeoutError, UnicodeError, OSError):
        raise CollectionError("provider request failed") from None
    finally:
        if connection is not None:
            connection.close()
    return decode_observation(text, station_id, clock())
