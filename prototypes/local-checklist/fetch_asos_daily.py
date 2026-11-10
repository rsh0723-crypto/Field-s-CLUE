"""Fetch and validate daily KMA ASOS observations for a local replay."""

import argparse
import csv
import getpass
import json
import os
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

ENDPOINT = "https://apis.data.go.kr/1360000/AsosDalyInfoService/getWthrDataList"
FIELDS = ("tm", "stnId", "avgTa", "sumRn", "avgRhm")


def fetch_rows(key, station, start, end):
    day_count = (end - start).days + 1
    params = {
        "serviceKey": key,
        "numOfRows": day_count,
        "pageNo": 1,
        "dataType": "JSON",
        "dataCd": "ASOS",
        "dateCd": "DAY",
        "startDt": start.strftime("%Y%m%d"),
        "endDt": end.strftime("%Y%m%d"),
        "stnIds": station,
    }
    try:
        with urlopen(f"{ENDPOINT}?{urlencode(params)}", timeout=30) as response:
            payload = json.load(response)
    except (OSError, ValueError) as exc:
        status = getattr(exc, "code", None)
        detail = f" (HTTP {status})" if status else ""
        raise ValueError(f"ASOS 요청 또는 JSON 해석 실패{detail}") from None

    response = payload.get("response", {})
    if response.get("header", {}).get("resultCode") != "00":
        raise ValueError("ASOS 정상 응답을 받지 못했습니다. 활용 승인과 인증키를 확인하세요.")
    items = response.get("body", {}).get("items") or {}
    return items.get("item", [])


def validate_rows(rows, station, start, end):
    rows = sorted(rows, key=lambda row: row["tm"])
    expected = [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]
    if [row["tm"] for row in rows] != expected:
        raise ValueError("응답 날짜에 누락, 중복 또는 범위 불일치가 있습니다.")
    if any(str(row["stnId"]) != station for row in rows):
        raise ValueError("응답에 다른 관측소의 자료가 포함돼 있습니다.")
    return [{field: row.get(field) for field in FIELDS} for row in rows]


def summarize(rows):
    monthly = {}
    for row in rows:
        monthly.setdefault(row["tm"][:7], []).append(row)

    for month, month_rows in monthly.items():
        rainfall = ["" if row["sumRn"] is None else str(row["sumRn"]).strip() for row in month_rows]
        reported = [Decimal(value) for value in rainfall if value]
        yield {
            "month": month,
            "observation_days": len(month_rows),
            "positive_rain_days": sum(value > 0 for value in reported),
            "blank_rain_days": len(month_rows) - len(reported),
            "recorded_rain_sum_mm": format(sum(reported), ".1f") if reported else None,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", default="136")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2023, 6, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2023, 7, 31))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.station.isascii() or not args.station.isdigit():
        parser.error("관측소 번호는 숫자로 입력하세요.")
    if not 1 <= (args.end - args.start).days + 1 <= 366:
        parser.error("조회 기간은 1~366일이어야 합니다.")

    key = (os.environ.get("ASOS_DAILY_API_KEY") or getpass.getpass("ASOS Decoding 키: ")).strip()
    if not key:
        parser.error("ASOS Decoding 키가 비어 있습니다.")
    output = args.output or Path("data/local") / (
        f"andong_asos_{args.station}_{args.start:%Y%m%d}_{args.end:%Y%m%d}.csv"
        if args.station == "136" else f"asos_{args.station}_{args.start:%Y%m%d}_{args.end:%Y%m%d}.csv"
    )
    try:
        rows = validate_rows(fetch_rows(key, args.station, args.start, args.end),
                             args.station, args.start, args.end)
        summary = list(summarize(rows))
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8-sig", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    except FileExistsError:
        parser.exit(1, "출력 파일이 이미 있습니다. 다른 --output 경로를 지정하세요.\n")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        parser.exit(1, "ASOS 수집 실패. 승인·키, 응답 날짜·관측소, 출력 경로를 확인하세요.\n")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"저장 완료 ({len(rows)}행): {output}")


if __name__ == "__main__":
    main()
