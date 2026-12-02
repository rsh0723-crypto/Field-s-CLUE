"""Soil and fertilizer OpenAPI probe (국립농업과학원 SoilEnviron). Operator-only, read-only.

Checks what the approved services really return before anything is built on them
(docs/soil-fertilizer.md). No database access; prints field names and values to the terminal.
Run it on the operator PC; a parcel code (PNU) typed here stays on that PC.

    uv run --directory backend python -m app.soil_probe standard --crop-code 00001
    uv run --directory backend python -m app.soil_probe find-standard --name 고추
    uv run --directory backend python -m app.soil_probe prescription --pnu P --crop-code C
    uv run --directory backend python -m app.soil_probe chemistry --url URL --pnu P

The key (SoilEnviron_OPENAPI_KEY) is never printed. HTTPS only, no redirects. No Accept header
(NCPMS returned 404 to "Accept: application/json"; the same is avoided here).
"""

import argparse
import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import Request, build_opener
from xml.etree import ElementTree

from app.config import Settings
from app.forecast import NoRedirect

BASE = "https://apis.data.go.kr/1390802/SoilEnviron/"
# Operation names are not confirmed (the pages list Korean names only): pass --url with the
# 요청주소 shown on the approved data.go.kr page if these return 404.
STANDARD = BASE + "FrtlzrStdUse/getSoilFrtlzrStdUse"
PRESCRIPTION = BASE + "FrtlzrUse/getSoilFrtlzrUse"
MAX_BYTES = 2 * 1024 * 1024


class ProbeError(Exception):
    """Safe operator message; never the key or the request URL."""


def _key(raw: str) -> str:
    # data.go.kr shows an encoded and a decoded key; either works here (never double-encoded).
    key = raw.strip()
    return unquote(key) if "%" in key else key


def flatten(xml_text: str) -> dict:
    """Header codes and every <item> as {tag: text}, whatever the service names its fields."""
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        raise ProbeError("응답이 XML이 아닙니다. 요청 주소를 확인하세요.") from None
    header = {child.tag: (child.text or "").strip() for child in root.iter()
              if child.tag in {"resultCode", "resultMsg", "result_Code", "result_Msg",
                               "returnAuthMsg", "returnReasonCode", "errMsg", "totalCount"}}
    items = [{child.tag: (child.text or "").strip() for child in item}
             for item in root.iter("item")]
    return {"header": header, "items": items}


def call(url: str, params: dict[str, str], key: str, opener=None) -> dict:
    if not url.startswith(BASE):
        raise ProbeError(f"요청 주소는 {BASE} 로 시작해야 합니다.")
    request = Request(url + "?" + urlencode({"serviceKey": _key(key), **params}))
    try:
        with (opener or build_opener(NoRedirect())).open(request, timeout=15) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        raise ProbeError(f"HTTP {error.code}. 요청 주소·활용신청 승인 상태를 확인하세요.") from None
    except (URLError, OSError, TimeoutError):
        raise ProbeError("HTTPS 요청에 실패했습니다. HTTP로 바꾸지 않습니다.") from None
    if len(raw) > MAX_BYTES:
        raise ProbeError("응답이 너무 큽니다.")
    text = raw.decode("utf-8-sig", errors="replace")
    if key and (key in text or _key(key) in text):
        raise ProbeError("응답에 키가 들어 있어 출력하지 않습니다.")
    return flatten(text)


def find_standard(name: str, key: str, start: int, stop: int, opener=None,
                  pause: float = 0.1, sleep=time.sleep, url: str = STANDARD) -> list[dict]:
    """Standard-use crop codes whose crop name contains `name` (the code table is not public)."""
    found = []
    for number in range(start, stop + 1):
        code = f"{number:05d}"
        result = call(url, {"fstd_Crop_Code": code}, key, opener)
        for item in result["items"]:
            if name in item.get("fstd_Crop_Nm", ""):
                found.append({"code": code, "name": item["fstd_Crop_Nm"]})
        if number < stop:
            sleep(pause)
    return found


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    standard = commands.add_parser("standard", help="작물별 비료 표준사용량 1건")
    standard.add_argument("--crop-code", required=True)
    standard.add_argument("--url", default=STANDARD)
    finder = commands.add_parser("find-standard", help="작물 이름으로 표준사용량 작물코드 찾기")
    finder.add_argument("--name", required=True)
    finder.add_argument("--from", dest="start", type=int, default=1)
    finder.add_argument("--to", dest="stop", type=int, default=300)
    finder.add_argument("--url", default=STANDARD)
    prescription = commands.add_parser("prescription", help="필지(PNU) 비료사용처방 1건")
    prescription.add_argument("--pnu", required=True)
    prescription.add_argument("--crop-code", required=True)
    prescription.add_argument("--url", default=PRESCRIPTION, help="벼 이외 작물 요청주소")
    chemistry = commands.add_parser("chemistry", help="토양검정 화학성 상세정보 V2")
    chemistry.add_argument("--url", required=True, help="data.go.kr 상세 페이지의 요청주소")
    place = chemistry.add_mutually_exclusive_group(required=True)
    place.add_argument("--pnu")
    place.add_argument("--stdg", help="법정동코드 10자리")
    chemistry.add_argument("--param", action="append", default=[],
                           help="추가 요청 변수 name=value (명세 확인용)")
    args = parser.parse_args(argv)

    key = Settings().soil_environ_api_key.get_secret_value()
    try:
        if not key:
            raise ProbeError("SoilEnviron_OPENAPI_KEY를 저장소 최상위 폴더의 .env에 설정하세요.")
        if args.command == "standard":
            result = call(args.url, {"fstd_Crop_Code": args.crop_code}, key)
        elif args.command == "find-standard":
            result = {"matches": find_standard(args.name, key, args.start, args.stop,
                                               url=args.url)}
        elif args.command == "prescription":
            result = call(args.url, {"PNU_Code": args.pnu, "crop_Code": args.crop_code}, key)
        else:
            params = dict(item.split("=", 1) for item in args.param if "=" in item)
            params |= {"PNU_CD": args.pnu} if args.pnu else {"STDG_CD": args.stdg}
            url = args.url.split("?", 1)[0]
            if urlsplit(url).scheme != "https":
                raise ProbeError("HTTPS 요청주소만 씁니다.")
            result = call(url, params, key)
    except ProbeError as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
