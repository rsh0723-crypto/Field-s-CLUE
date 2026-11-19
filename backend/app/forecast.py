"""Bounded HTTPS KMA client. Credentials and provider bodies never reach logs/errors."""

import json
import re
import time
from datetime import datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree

from app.weather.summary import KST

ENDPOINT = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
MAX_PAGE_BYTES = 2 * 1024 * 1024


class ForecastError(Exception):
    """Only safe application messages, never raw response data or request URLs."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def release_time(now: datetime):
    cutoff = now.astimezone(KST) - timedelta(hours=1)
    candidates = [
        (cutoff - timedelta(days=day)).replace(hour=hour, minute=0, second=0, microsecond=0)
        for day in (0, 1)
        for hour in (2, 5, 8, 11, 14, 17, 20, 23)
    ]
    return max(value for value in candidates if value <= cutoff)


def provider_code(code):
    if code in {"03", "3"}:
        return "해당 발표의 예보가 아직 없어요. 잠시 후 다시 갱신해 주세요."
    if code in {"20", "30", "31", "32", "SERVICE_KEY_IS_NOT_REGISTERED_ERROR"}:
        return "기상청 키의 등록·승인 상태를 확인해 주세요."
    if code in {"22", "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR"}:
        return "기상청 호출 한도를 확인한 뒤 다시 시도해 주세요."
    return "기상청에서 정상 예보를 받지 못했어요. 기존 점검표는 유지됩니다."


def download_page(params, timeout):
    # Do not follow redirects: the key must stay on the fixed HTTPS endpoint.
    opener = build_opener(NoRedirect())
    request = Request(ENDPOINT + "?" + urlencode(params), headers={"Accept": "application/json"})
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(MAX_PAGE_BYTES + 1)
    except HTTPError as exc:
        message = (
            "기상청 요청이 거절됐어요. 키 승인 상태와 네트워크 접근을 확인해 주세요."
            if exc.code in {401, 403}
            else provider_code("22" if exc.code == 429 else "")
        )
        raise ForecastError(message) from None
    except (URLError, OSError, TimeoutError):
        raise ForecastError(
            "기상청에 연결하지 못했어요. 연결 상태를 확인한 뒤 다시 시도해 주세요."
        ) from None
    if len(data) > MAX_PAGE_BYTES:
        raise ForecastError("기상청 응답 크기가 예상 범위를 벗어났어요.")
    try:
        text = data.decode("utf-8-sig")
        if text.lstrip().startswith("<"):
            # KMA can return XML errors even when JSON was requested.
            if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
                raise ValueError
            root = ElementTree.fromstring(text)
            code = root.findtext(".//returnAuthMsg", default="")
            raise ForecastError(provider_code(code))
        result = json.loads(text)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except (UnicodeError, ValueError, ElementTree.ParseError):
        raise ForecastError(
            "기상청 응답 형식을 확인하지 못했어요. 기존 점검표는 유지됩니다."
        ) from None


def fetch_forecast(key, nx, ny, issued):
    if re.search(r"%[0-9a-fA-F]{2}", key):
        key = unquote(key)
    params = {
        "serviceKey": key,
        "dataType": "JSON",
        "numOfRows": 1000,
        "base_date": issued.strftime("%Y%m%d"),
        "base_time": issued.strftime("%H%M"),
        "nx": nx,
        "ny": ny,
    }
    deadline = time.monotonic() + 30
    items = []
    expected_total = None
    for page in range(1, 11):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ForecastError("예보 수집 시간이 초과됐어요. 잠시 후 다시 시도해 주세요.")
        result = download_page(params | {"pageNo": page}, timeout=min(8, remaining))
        try:
            response = result["response"]
            code = str(response["header"]["resultCode"])
            if code != "00":
                raise ForecastError(provider_code(code))
            body = response["body"]
            total = int(body["totalCount"])
            rows = body["items"]["item"]
            if not 1 <= total <= 10000 or not isinstance(rows, list) or not rows:
                raise ValueError
            if expected_total is not None and total != expected_total:
                raise ValueError
            expected_total = total
            for row in rows:
                if (
                    str(row["baseDate"]),
                    str(row["baseTime"]).zfill(4),
                    int(row["nx"]),
                    int(row["ny"]),
                ) != (params["base_date"], params["base_time"], nx, ny):
                    raise ValueError
                # Normalize numeric date fields without changing values.
                row["baseDate"] = str(row["baseDate"])
                row["baseTime"] = str(row["baseTime"]).zfill(4)
                row["fcstDate"] = str(row["fcstDate"])
                row["fcstTime"] = str(row["fcstTime"]).zfill(4)
            items.extend(rows)
            if len(items) > total:
                raise ValueError
            if len(items) == total:
                return {
                    "response": {
                        "header": {"resultCode": "00"},
                        "body": {"totalCount": total, "items": {"item": items}},
                    }
                }
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ForecastError(
                "기상청 예보의 페이지·발표 시각·격자를 확인하지 못했어요."
            ) from None
    raise ForecastError("기상청 예보의 전체 페이지를 가져오지 못했어요.")
