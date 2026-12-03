"""Korean address lookup; coordinates and provider credentials remain server-side."""

import json
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from secrets import token_urlsafe
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from app.forecast import NoRedirect
from app.weather.grid import kma_grid

ENDPOINT = "https://dapi.kakao.com/v2/local/search/address.json"
MAX_BYTES = 512 * 1024
TTL = 300


class AddressError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


@dataclass
class AddressMatch:
    label: str = field(repr=False)
    kind: str
    latitude: float = field(repr=False)
    longitude: float = field(repr=False)
    nx: int
    ny: int
    # Parcel number (PNU) and lot address from the 지번 part of the result; server-only, used
    # for the soil test lookup the person agrees to (docs/soil-fertilizer.md).
    pnu: str | None = field(default=None, repr=False)
    jibun: str | None = field(default=None, repr=False)


def parcel_of(document: dict) -> tuple[str | None, str | None]:
    """PNU from Kakao's 지번 address: 법정동코드 10 + 산 여부 1 (1 일반, 2 산) + 본번 4 + 부번 4."""
    lot = document.get("address")
    if not isinstance(lot, dict):
        return None, None
    code, main = str(lot.get("b_code") or ""), str(lot.get("main_address_no") or "")
    sub = str(lot.get("sub_address_no") or "0")
    if not (len(code) == 10 and code.isdigit() and main.isdigit() and sub.isdigit()
            and 0 < int(main) < 10000 and int(sub) < 10000):
        return None, None
    mountain = "2" if lot.get("mountain_yn") == "Y" else "1"
    label = lot.get("address_name")
    jibun = label if isinstance(label, str) and 1 <= len(label) <= 200 else None
    return f"{code}{mountain}{int(main):04d}{int(sub):04d}", jibun


def lookup_address(query, key):
    request = Request(
        ENDPOINT + "?" + urlencode({"query": query, "size": 10}),
        headers={"Authorization": "KakaoAK " + key, "Accept": "application/json"},
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=6) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        if error.code == 429:
            raise AddressError(
                "주소 검색 한도에 도달했어요. 잠시 후 다시 검색해 주세요.", 429
            ) from None
        raise AddressError(
            "주소 검색을 사용할 수 없어요. 관리자에게 연결 설정 확인을 요청해 주세요."
        ) from None
    except (URLError, OSError, TimeoutError):
        raise AddressError("주소 검색에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.") from None
    try:
        if len(raw) > MAX_BYTES:
            raise ValueError
        documents = json.loads(raw.decode("utf-8-sig"))["documents"]
        if not isinstance(documents, list) or len(documents) > 10:
            raise ValueError
        matches = []
        seen = set()
        for document in documents:
            kind = document.get("address_type")
            # A region or road without a parcel/building number is not a farm location.
            if kind not in {"REGION_ADDR", "ROAD_ADDR"}:
                continue
            label = document["address_name"]
            if not isinstance(label, str) or not 1 <= len(label) <= 200 or key in label:
                raise ValueError
            latitude, longitude = float(document["y"]), float(document["x"])
            if not (29 <= latitude <= 40 and 124 <= longitude <= 132):
                raise ValueError
            nx, ny = kma_grid(latitude, longitude)
            signature = (label, kind)
            if signature in seen:
                continue
            seen.add(signature)
            pnu, jibun = parcel_of(document)
            matches.append(AddressMatch(label, kind, latitude, longitude, nx, ny, pnu, jibun))
        return matches
    except (UnicodeError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise AddressError(
            "주소 검색 결과를 확인하지 못했어요. 더 구체적인 주소로 다시 검색해 주세요."
        ) from None


class AddressSearch:
    """Single-process demo guard and short-lived, farm-scoped opaque selections."""

    def __init__(self):
        self._network = threading.Lock()
        self._state = threading.Lock()
        self._attempts = deque()
        self._selections = {}

    def _prune(self, now):
        self._selections = {
            token: entry for token, entry in self._selections.items() if entry[2] > now
        }
        while self._attempts and now - self._attempts[0] >= 60:
            self._attempts.popleft()

    def search(self, farm_id, query, key):
        if not key:
            raise AddressError(
                "주소 검색을 준비 중이에요. 관리자에게 문의하거나 좌표 직접 입력을 사용해 주세요.",
                503,
            )
        if not self._network.acquire(blocking=False):
            raise AddressError("주소 검색 중이에요. 잠시 후 다시 시도해 주세요.", 429)
        try:
            with self._state:
                now = time.monotonic()
                self._prune(now)
                if len(self._attempts) >= 30:
                    raise AddressError("검색이 많아요. 1분 뒤 다시 검색해 주세요.", 429)
                self._attempts.append(now)
            matches = lookup_address(query, key)
            results = []
            with self._state:
                now = time.monotonic()
                self._prune(now)
                for match in matches:
                    while len(self._selections) >= 100:
                        self._selections.pop(next(iter(self._selections)))
                    token = token_urlsafe(32)
                    self._selections[token] = (farm_id, match, now + TTL)
                    results.append({
                        "selection_token": token,
                        "address": match.label,
                        "address_type": match.kind,
                        "grid_nx": match.nx,
                        "grid_ny": match.ny,
                        # The lot address only (never the PNU); fertilizer search shows it.
                        "jibun": match.jibun if match.pnu else None,
                    })
            return results
        finally:
            self._network.release()

    def selected(self, farm_id, token):
        with self._state:
            self._prune(time.monotonic())
            entry = self._selections.get(token)
            if entry is None or entry[0] != farm_id:
                raise AddressError(
                    "검색 결과가 만료됐어요. 주소를 다시 검색하고 선택해 주세요.", 410
                )
            return entry[1]
