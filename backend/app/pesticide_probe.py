"""D5 pesticide registration probe (농약안전정보시스템 OpenAPI). Operator-only, read-only.

Calls the search-list service once over HTTPS and writes what came back to a file, so a person
can check the real response fields before anything is shown in the app (C5). No database access.

    uv run --no-sync python -m app.pesticide_probe --out /tmp/psis-probe.json
    uv run --no-sync python -m app.pesticide_probe --file saved.xml --out /tmp/psis-probe.json

The published guide lists ``http://psis.rda.go.kr/openApi/service.do``. The key is never sent over
plain HTTP: this command only tries HTTPS and stops on failure. cropName/diseaseWeedName are
response fields in the guide; whether the list accepts them as filters is not confirmed, so the
file counts matching rows separately. ``--param name=value`` adds or overrides a parameter.
"""

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from xml.etree import ElementTree

from app.config import Settings
from app.forecast import NoRedirect

ENDPOINT = "https://psis.rda.go.kr/openApi/service.do"
MAX_BYTES = 2 * 1024 * 1024
SAMPLE_ITEMS = 50
# Fields named in the public guide; only used to report which ones the response actually has.
GUIDE_FIELDS = ("cropName", "diseaseWeedName", "useName", "pestiKorName", "pestiBrandName",
                "compName", "engName", "pestiCode", "diseaseUseSeq")


class ProbeError(Exception):
    """Safe operator message; never the key or the request URL."""


def request_params(key: str, crop: str, disease: str, service_type: str,
                   extra: dict[str, str]) -> dict[str, str]:
    params = {"apiKey": key, "serviceCode": "SVC01", "serviceType": service_type,
              "displayCount": "50", "startPoint": "1", "cropName": crop,
              "diseaseWeedName": disease}
    params.update(extra)
    return {name: value for name, value in params.items() if value != ""}


def fetch(params: dict[str, str], opener=None) -> tuple[int, str, bytes]:
    request = Request(ENDPOINT + "?" + urlencode(params), headers={"Accept": "*/*"})
    opener = opener or build_opener(NoRedirect())
    try:
        # HTTPS only, no redirects, certificate checks on. Never print the request URL.
        with opener.open(request, timeout=15) as response:
            return (response.status, response.headers.get("Content-Type", ""),
                    response.read(MAX_BYTES + 1))
    except HTTPError as error:
        raise ProbeError(
            f"농약안전정보시스템 HTTPS 요청이 {error.code}로 거절됐습니다. "
            "키 승인·서비스 상태를 확인하세요. HTTP로 바꾸지 않습니다. DB는 변경하지 않았습니다."
        ) from None
    except (URLError, OSError, TimeoutError):
        raise ProbeError(
            "농약안전정보시스템 HTTPS 연결에 실패했습니다. "
            "HTTP로 바꾸거나 인증서 검증을 끄지 않습니다. "
            "브라우저에서 받은 응답 파일이 있으면 --file로 분석하세요. DB는 변경하지 않았습니다."
        ) from None


def _scrub(text: str, key: str) -> str:
    return text.replace(key, "[apiKey]") if key else text


def _xml_items(root: ElementTree.Element) -> tuple[list[dict], dict]:
    """The most repeated leaf-only element is the item; other leaf values are header fields."""
    groups = [e for e in root.iter() if len(e) and all(len(child) == 0 for child in e)]
    tags = [e.tag for e in groups]
    item_tag = max(set(tags), key=tags.count) if tags else None
    items = [e for e in groups if e.tag == item_tag]
    if len(items) == 1 and not any(child.tag in GUIDE_FIELDS for child in items[0]):
        items = []  # one leaf group without known fields (an error page) is not a list
    inside = {id(child) for e in items for child in e}
    rows = [{child.tag: (child.text or "").strip() for child in e} for e in items]
    header = {e.tag: (e.text or "").strip() for e in root.iter()
              if len(e) == 0 and id(e) not in inside}
    return rows, header


def _json_items(data) -> tuple[list[dict], dict]:
    best: list[dict] = []
    header: dict = {}

    def walk(value):
        nonlocal best
        if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
            if len(value) > len(best):
                best = value
        if isinstance(value, dict):
            for name, child in value.items():
                if isinstance(child, (str, int, float)) and not isinstance(child, bool):
                    header.setdefault(name, child)
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(data)
    return best, header


def analyse(raw: bytes, key: str, crop: str, disease: str) -> dict:
    if len(raw) > MAX_BYTES:
        raise ProbeError("응답이 2MB를 넘어 분석하지 않았습니다.")
    text = _scrub(raw.decode("utf-8-sig", errors="replace"), key)
    body = text.lstrip()
    if body.startswith("<"):
        try:
            # ElementTree never fetches external entities; the body is size-capped above.
            rows, header = _xml_items(ElementTree.fromstring(body.encode()))
            form = "xml"
        except ElementTree.ParseError:
            rows, header, form = [], {}, "html_or_broken_xml"
    elif body.startswith(("{", "[")):
        try:
            rows, header = _json_items(json.loads(body))
            form = "json"
        except ValueError:
            rows, header, form = [], {}, "broken_json"
    else:
        rows, header, form = [], {}, "text"
    fields = sorted({name for row in rows for name in row})

    def has(row, name, word):
        return word in str(row.get(name, ""))

    matching = [row for row in rows if has(row, "cropName", crop)
                and has(row, "diseaseWeedName", disease)]
    return {
        "format": form,
        "header": {k: _scrub(str(v), key)[:200] for k, v in header.items()},
        "item_count": len(rows),
        "fields": fields,
        "guide_fields_present": [f for f in GUIDE_FIELDS if f in fields],
        "guide_fields_missing": [f for f in GUIDE_FIELDS if f not in fields],
        "matching_crop_and_disease": len(matching),
        "other_rows": len(rows) - len(matching),
        "sample_items": (matching or rows)[:SAMPLE_ITEMS],
        "body_preview": text[:1500] if not rows else "",
    }


def parse_extra(values: list[str]) -> dict[str, str]:
    extra = {}
    for value in values:
        name, sep, setting = value.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,40}", name) or name == "apiKey":
            raise ProbeError(f"--param 형식은 이름=값입니다(apiKey 제외): {name or value}")
        extra[name] = setting
    return extra


def run(argv: list[str] | None = None, settings: Settings | None = None, opener=None,
        now: datetime | None = None) -> dict:
    parser = argparse.ArgumentParser(prog="python -m app.pesticide_probe")
    parser.add_argument("--crop", default="고추")
    parser.add_argument("--disease", default="탄저병")
    parser.add_argument("--service-type", default="AA001",
                        help="응답 형식 코드. 안내서에 XML·Ajax 두 가지가 있다(코드값 미확인)")
    parser.add_argument("--param", action="append", default=[], help="추가·변경 요청 변수 이름=값")
    parser.add_argument("--file", help="이미 받은 응답 파일을 분석(네트워크 호출 없음)")
    parser.add_argument("--out", required=True, help="결과 JSON 파일 경로")
    args = parser.parse_args(argv)
    settings = settings or Settings()
    key = settings.pesticide_api_key.get_secret_value()
    now = now or datetime.now(UTC)
    params = request_params("", args.crop, args.disease, args.service_type,
                            parse_extra(args.param))
    if args.file:
        try:
            raw = Path(args.file).read_bytes()[:MAX_BYTES + 1]
        except OSError:
            raise ProbeError("응답 파일을 읽지 못했습니다. 경로를 확인하세요.") from None
        status, content_type, mode = None, "", "operator_file"
    else:
        if not key:
            raise ProbeError(
                "Render Environment에 Pesticide_Registration_OPENAPI_KEY를 등록하세요."
            )
        status, content_type, raw = fetch({**params, "apiKey": key}, opener)
        mode = "psis_api"
    result = {
        "queried_at": now.isoformat(),
        "source_mode": mode,
        "endpoint": ENDPOINT if mode == "psis_api" else None,
        "request": {**params, "apiKey": "<서버 키 · 기록 안 함>"} if mode == "psis_api" else None,
        "http_status": status,
        "content_type": content_type,
        "bytes": len(raw),
        "notice": "조회 결과 확인용. 앱 표시(C5) 전 사람이 필드·작물·병해충 일치를 확인한다. "
                  "DB는 변경하지 않았다.",
        **analyse(raw, key, args.crop, args.disease),
    }
    out = Path(args.out)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    try:
        result = run(argv)
    except ProbeError as error:
        print(json.dumps({"status": "failed", "message": str(error)}, ensure_ascii=False))
        return 1
    summary = {k: result[k] for k in ("source_mode", "http_status", "format", "item_count",
                                      "matching_crop_and_disease", "guide_fields_missing")}
    print(json.dumps({"status": "written", **summary, "header": result["header"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
