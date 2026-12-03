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
# 2026-12-03: the standard-use path is named on its data.go.kr page; the soil test paths
# answered `discover` on the operator PC. The prescription path is still unknown.
STANDARD = BASE + "FrtlzrStdUse/getSoilFrtlzrQyList"
CHEMISTRY = BASE + "SoilExam/V2/getSoilExam"
PRESCRIPTION = BASE + "FrtlzrUse/getSoilFrtlzrExamInfo"  # data.go.kr preview (user, 12-03)
SAMPLE_PNU = "5271033027106720012"  # the data.go.kr page's example parcel (has a soil test)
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


def _error_body(error: HTTPError, key: str) -> str:
    """The gateway's error text (e.g. returnAuthMsg), short and with any key removed."""
    from urllib.parse import quote

    try:
        text = error.read(4000).decode("utf-8", errors="replace")
    except (OSError, AttributeError, TypeError):
        return ""
    for secret in {key, _key(key), quote(_key(key), safe="")} - {""}:
        text = text.replace(secret, "[키]")
    try:
        found = flatten(text)["header"]
        if found:
            return ", ".join(f"{name}={value}" for name, value in found.items() if value)
    except ProbeError:
        pass
    return " ".join(text.split())[:300]


def call(url: str, params: dict[str, str], key: str, opener=None) -> dict:
    if not url.startswith(BASE):
        raise ProbeError(f"요청 주소는 {BASE} 로 시작해야 합니다.")
    request = Request(url + "?" + urlencode({"serviceKey": _key(key), **params}))
    try:
        with (opener or build_opener(NoRedirect())).open(request, timeout=15) as response:
            raw = response.read(MAX_BYTES + 1)
    except HTTPError as error:
        detail = _error_body(error, key)
        raise ProbeError(f"HTTP {error.code}. 요청 주소·활용신청 승인 상태를 확인하세요."
                         + (f" 응답: {detail}" if detail else "")) from None
    except (URLError, OSError, TimeoutError):
        raise ProbeError("HTTPS 요청에 실패했습니다. HTTP로 바꾸지 않습니다.") from None
    if len(raw) > MAX_BYTES:
        raise ProbeError("응답이 너무 큽니다.")
    text = raw.decode("utf-8-sig", errors="replace")
    if key and (key in text or _key(key) in text):
        raise ProbeError("응답에 키가 들어 있어 출력하지 않습니다.")
    found = flatten(text)
    if not found["header"] and not found["items"]:
        # Unfamiliar shape (2026-12-03: SoilExam answered with neither): show it to read the fields.
        found["raw_preview"] = " ".join(text.split())[:2000]
    return found


# The prescription page's sample crop code is 01001 and the standard-use page's is 00001, so codes
# look grouped by their first three digits. The survey tries the first codes of each group.
SURVEY = "1-30,1001-1030,2001-2030,3001-3030,4001-4030,5001-5030,6001-6030,7001-7030,8001-8030"


def code_ranges(text: str) -> list[int]:
    numbers = []
    for part in text.split(","):
        low, _, high = part.strip().partition("-")
        numbers += range(int(low), int(high or low) + 1)
    return numbers


def find_standard(name: str, key: str, ranges: str = SURVEY, opener=None, pause: float = 0.1,
                  sleep=time.sleep, url: str = STANDARD, max_calls: int = 400,
                  code_param: str = "fstd_Crop_Code", extra: dict | None = None) -> dict:
    """Crop codes that answer, and those whose crop name contains `name`.

    The code table is not published with the API, so codes are tried in ranges. The report also
    lists every crop that answered and the result codes seen, so a person can see the scheme.
    """
    numbers = code_ranges(ranges)[:max_calls]
    crops, codes, stopped = [], {}, None
    for index, number in enumerate(numbers):
        code = f"{number:05d}"
        try:
            result = call(url, {**(extra or {}), code_param: code}, key, opener)
        except ProbeError as error:
            stopped = f"{code}에서 멈춤: {error}"
            break
        header = result["header"]
        status = header.get("resultCode") or header.get("result_Code") or "?"
        message = header.get("resultMsg") or header.get("result_Msg") or ""
        codes[f"{status} {message}".strip()] = codes.get(f"{status} {message}".strip(), 0) + 1
        for item in result["items"]:
            crop = item.get("fstd_Crop_Nm") or item.get("crop_Nm") or ""
            if crop:
                crops.append({"code": code, "name": crop})
        if index < len(numbers) - 1:
            sleep(pause)
    return {"tried": sum(codes.values()), "answered": len(crops),
            "matches": [crop for crop in crops if name in crop["name"]], "crops": crops,
            "result_codes": codes, "stopped": stopped}


# data.go.kr shows these services by base address and Korean operation names only (2026-12-02),
# so `discover` asks the gateway which path exists: "12 NO_OPENAPI_SERVICE" means no such path.
CANDIDATES = {
    "FrtlzrStdUse": ["/getSoilFrtlzrQyList"],
    # Same naming family as getSoilFrtlzrQyList / getSoilExam; first round (get…Use…) failed.
    "FrtlzrUse": ["/getSoilFrtlzrExamList", "/getSoilFrtlzrExamRiceList", "/getSoilFrtlzrList",
                  "/getSoilFrtlzrRiceList", "/getSoilFrtlzrCropList", "/getSoilFrtlzrQyExamList",
                  "/getSoilFrtlzrPrscList", "/getSoilFrtlzrPrscrptnList", "/getSoilFrtlzrUseList",
                  "/getSoilFrtlzrRiceQyList", "/getSoilFrtlzrCropQyList", "/getSoilFrtlzrExam",
                  "/V2/getSoilFrtlzrExamList", "/V2/getSoilFrtlzrQyList"],
    "SoilExam/V2": ["", "/getSoilExam", "/getSoilExamList", "/getSoilExamInfo",
                    "/getSoilExamDetail", "/getSoilExamChem", "/getSoilExamDetailInfo"],
}


def discover(service: str, key: str, opener=None, pause: float = 0.1,
             sleep=time.sleep) -> list[dict]:
    """Which candidate paths of one service exist (any answer other than 'no such service')."""
    results = []
    for index, suffix in enumerate(CANDIDATES[service]):
        url = BASE + service + suffix
        try:
            found = call(url, {}, key, opener)
            results.append({"path": service + suffix, "exists": True,
                            "answer": found["header"] or "응답 받음(필수 변수 없이)"})
        except ProbeError as error:
            missing = "NO_OPENAPI_SERVICE" in str(error) or "returnReasonCode=12" in str(error)
            results.append({"path": service + suffix, "exists": not missing,
                            "answer": str(error)[:200]})
        if index < len(CANDIDATES[service]) - 1:
            sleep(pause)
    return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    standard = commands.add_parser("standard", help="작물별 비료 표준사용량 1건")
    standard.add_argument("--crop-code", required=True)
    standard.add_argument("--url", default=STANDARD)
    finder = commands.add_parser("find-standard", help="작물 이름으로 표준사용량 작물코드 찾기")
    finder.add_argument("--name", required=True)
    finder.add_argument("--ranges", default=SURVEY,
                        help="시도할 코드 범위, 예: 1-300,1001-1300 (최대 --max-calls회)")
    finder.add_argument("--max-calls", type=int, default=400)
    finder.add_argument("--url", default=STANDARD)
    prescription = commands.add_parser("prescription", help="필지(PNU) 비료사용처방 1건")
    prescription.add_argument("--pnu", required=True)
    prescription.add_argument("--crop-code", required=True)
    prescription.add_argument("--url", default=PRESCRIPTION, help="벼 이외 작물 요청주소")
    rx = commands.add_parser("find-prescription",
                             help="작물 이름으로 비료사용처방 작물코드 찾기(예시 필지로 조회)")
    rx.add_argument("--name", required=True)
    rx.add_argument("--pnu", default=SAMPLE_PNU)
    rx.add_argument("--ranges", default=SURVEY)
    rx.add_argument("--max-calls", type=int, default=400)
    discoverer = commands.add_parser("discover", help="서비스의 실제 요청 경로 찾기")
    discoverer.add_argument("--service", choices=sorted(CANDIDATES), action="append",
                            help="기본: 세 서비스 모두")
    chemistry = commands.add_parser("chemistry", help="토양검정 화학성 상세정보 V2")
    chemistry.add_argument("--url", default=CHEMISTRY)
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
            result = find_standard(args.name, key, args.ranges, url=args.url,
                                   max_calls=args.max_calls)
        elif args.command == "find-prescription":
            result = find_standard(args.name, key, args.ranges, url=PRESCRIPTION,
                                   max_calls=args.max_calls, code_param="crop_Code",
                                   extra={"PNU_Code": args.pnu})
        elif args.command == "discover":
            result = {service: discover(service, key) for service in
                      (args.service or sorted(CANDIDATES))}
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
