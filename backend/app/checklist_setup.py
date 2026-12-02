"""Operator-only initial checklist recovery; no source files or public collection route."""

import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.checklists import ImportInput, generate, persist_generated, plain, stamp, utc_now
from app.config import Settings
from app.database import database_engine
from app.farm_location import saved_grid
from app.forecast import ForecastError, NoRedirect, fetch_forecast, release_time
from app.models import Farm
from app.refresh import latest_batch

NCPMS_ENDPOINT = "https://ncpms.rda.go.kr/npmsAPI/service"
MAX_BYTES = 1024 * 1024


class SetupError(Exception):
    """Safe operator message; never a provider body, credential or database URL."""


def fetch_ncpms(key):
    if not key:
        raise SetupError("Render Environment에 NCPMS_OPENAPI_KEY를 등록하세요.")
    params = {"apiKey": key, "serviceCode": "SVC05", "sickKey": "D00000195"}
    request = Request(
        # No Accept header: NCPMS returns 404 to "Accept: application/json" (2026-12-02).
        NCPMS_ENDPOINT + "?" + urlencode(params)
    )
    try:
        # HTTPS only, no redirects or certificate bypass. Never print the request URL.
        with build_opener(NoRedirect()).open(request, timeout=10) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        if error.code == 404:
            raise SetupError(
                "NCPMS HTTPS 경로가 404를 반환했습니다. 키 오류라고 단정할 수 없습니다. "
                "확보한 상세 JSON을 --ncpms-file 옵션으로 가져오세요. DB는 변경하지 않았습니다."
            ) from None
        raise SetupError(
            "NCPMS HTTPS 요청이 거절됐습니다. 승인·서비스 상태를 확인하거나 "
            "--ncpms-file로 확보한 상세를 가져오세요. DB는 변경하지 않았습니다."
        ) from None
    except (URLError, OSError, TimeoutError):
        raise SetupError(
            "NCPMS HTTPS 요청에 실패했습니다. 키 승인·서비스 상태를 확인하세요. "
            "HTTP로 전환하거나 인증서 검증을 끄지 않습니다. DB는 변경하지 않았습니다."
        ) from None
    return validate_ncpms(raw, key)


def validate_ncpms(raw, key=""):
    try:
        if len(raw) > MAX_BYTES:
            raise ValueError
        data = json.loads(raw.decode("utf-8-sig"))
        service = data["service"]
        if (
            service["cropName"] != "고추"
            or service["sickNameKor"] != "탄저병"
            or service.get("sickKey", "D00000195") != "D00000195"
        ):
            raise ValueError
        # Whitelist only the evidence used by the checklist. No API URLs or image fields.
        clean = {"cropName": "고추", "sickNameKor": "탄저병"}
        for field in ("symptoms", "developmentCondition"):
            clean[field] = plain(service[field])
            if not clean[field] or (key and key in clean[field]):
                raise ValueError
        return {"service": clean}
    except (UnicodeError, ValueError, KeyError, TypeError):
        raise SetupError(
            "NCPMS 고추 탄저병 상세의 증상·발생생태를 확인하지 못했습니다. "
            "DB는 변경하지 않았습니다."
        ) from None


def read_ncpms(path, key=""):
    try:
        with Path(path).open("rb") as source:
            raw = source.read(MAX_BYTES + 1)
    except OSError:
        raise SetupError("NCPMS 상세 파일을 읽지 못했습니다. 파일 경로를 확인하세요.") from None
    return validate_ncpms(raw, key)


def initial_checklist(engine, farm_id, ncpms_key, forecast_key, now, ncpms_file=None):
    """Fetch both validated sources before an atomic, initial-only database write."""
    with Session(engine) as session:
        if session.get(Farm, farm_id) is None:
            raise SetupError("밭 ID를 확인하세요. --list-farms로 목록을 확인할 수 있습니다.")
        existing = latest_batch(session, farm_id)
        if existing is not None:
            return "already_exists"
        location = saved_grid(session, farm_id)
        if location is None:
            raise SetupError("웹에서 해당 밭을 선택하고 밭 위치를 먼저 저장하세요.")
        grid = (location.grid_nx, location.grid_ny, location.version)
    if not forecast_key:
        raise SetupError("Render Environment에 ShortTerm_Forecast_OPENAPI_KEY를 등록하세요.")
    if ncpms_file is None:
        ncpms = fetch_ncpms(ncpms_key)
        provenance = {"collected_at_kst": stamp(utc_now()), "source_mode": "ncpms_api"}
    else:
        ncpms = read_ncpms(ncpms_file, ncpms_key)
        provenance = {
            "imported_at_kst": stamp(utc_now()), "source_mode": "operator_file",
            "source_collected_at": "unknown",
        }
    issued = release_time(now)
    forecast = fetch_forecast(forecast_key, grid[0], grid[1], issued)
    collected_at = utc_now()
    try:
        payload, release = generate(
            ImportInput(ncpms=ncpms, forecast=forecast, confirmed_mapping=True), collected_at
        )
        if (
            payload["forecast"]["state"] != "available"
            or (payload["forecast"]["nx"], payload["forecast"]["ny"]) != grid[:2]
            or release != issued
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, OverflowError):
        raise SetupError(
            "수집한 예보의 발표·격자·필수 항목 또는 유효 기간을 확인하지 못했습니다. "
            "DB는 변경하지 않았습니다."
        ) from None
    payload["forecast"].update(source="kma_api", collected_at_kst=stamp(collected_at))
    for item in payload["items"]:
        item["evidence"].update(provenance)
    # Recheck after requests. Do not replace an import or a newly changed location.
    with engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            connection.execute(text("SELECT pg_advisory_xact_lock(264906, 12)"))
        with Session(bind=connection) as session:
            current = saved_grid(session, farm_id)
            if current is None or (current.grid_nx, current.grid_ny, current.version) != grid:
                raise SetupError("수집 중 밭 위치가 변경됐습니다. 위치를 확인하고 다시 실행하세요.")
            if latest_batch(session, farm_id) is not None:
                return "already_exists"
        persist_generated(connection, farm_id, payload, release, collected_at)
    return "created"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list-farms", action="store_true")
    group.add_argument("--farm-id", type=UUID)
    parser.add_argument(
        "--ncpms-file", type=Path, help="확보한 고추 탄저병 상세 JSON (HTTPS 불가 시)"
    )
    args = parser.parse_args(argv)
    if args.ncpms_file is not None and args.farm_id is None:
        parser.error("--ncpms-file은 --farm-id와 함께 사용하세요.")
    engine = None
    try:
        settings = Settings()
        engine = database_engine(settings.database_url)
        if args.list_farms:
            with Session(engine) as session:
                ids = list(session.scalars(select(Farm.id).order_by(Farm.id)))
                print("Farm ID | 예보 격자 | 점검표 (이름·정확한 좌표는 출력하지 않음)")
                for farm_id in ids:
                    grid = saved_grid(session, farm_id)
                    coords = f"{grid.grid_nx},{grid.grid_ny}" if grid else "위치 등록 필요"
                    state = "있음" if latest_batch(session, farm_id) else "없음"
                    print(f"{farm_id} | {coords} | {state}")
                if not ids:
                    print("웹에서 합성 데모 밭을 먼저 등록하세요.")
            return 0
        result = initial_checklist(
            engine, str(args.farm_id),
            settings.ncpms_api_key.get_secret_value().strip(),
            settings.forecast_api_key.get_secret_value().strip(), utc_now(),
            ncpms_file=args.ncpms_file,
        )
        print(
            "이미 점검표가 있습니다. 웹의 최신 예보로 갱신을 사용하세요."
            if result == "already_exists"
            else "점검표를 저장했습니다. 웹에서 점검표 새로고침을 누르세요."
        )
        return 0
    except (SetupError, ForecastError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (SQLAlchemyError, HTTPException, ValueError):
        print("저장하지 못했습니다. DB 연결·마이그레이션과 밭 ID를 확인하세요.", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
