"""Count opaque codes in the local Plant119 symptom-image CSV."""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

from app.config import ROOT

_IMAGE = "이미지번호"
_CROP = "작목번호"
_SYMPTOM = "증상분류번호"
_COLUMNS = {_IMAGE, _CROP, _SYMPTOM}


def local_csv_path(relative_path: Path, root: Path) -> Path:
    if relative_path.anchor or ".." in relative_path.parts:
        raise ValueError("data/local/ 기준 상대 경로를 입력하세요.")
    base = root.resolve()
    source = (base / relative_path).resolve()
    if not source.is_relative_to(base) or source.suffix.lower() != ".csv":
        raise ValueError("data/local/ 안의 CSV 파일을 지정하세요.")
    return source


def summarize(path: Path) -> dict:
    image_ids = set()
    crops = Counter()
    symptoms = Counter()
    pairs = Counter()
    with path.open(encoding="cp949", newline="") as source:
        records = csv.DictReader(source, strict=True)
        columns = records.fieldnames or []
        if len(columns) != len(_COLUMNS) or set(columns) != _COLUMNS:
            raise ValueError("CSV 필수 열은 이미지번호, 작목번호, 증상분류번호입니다.")
        for record in records:
            if None in record or None in record.values():
                raise ValueError(f"CSV {records.line_num}행의 열 개수가 잘못됐습니다.")
            image, crop, symptom = (record[key].strip() for key in (_IMAGE, _CROP, _SYMPTOM))
            if not all((image, crop, symptom)):
                raise ValueError(f"CSV {records.line_num}행에 비어 있는 번호가 있습니다.")
            if image in image_ids:
                raise ValueError(f"CSV {records.line_num}행에 중복 이미지번호가 있습니다.")
            image_ids.add(image)
            crops[crop] += 1
            symptoms[symptom] += 1
            pairs[crop, symptom] += 1
    return {
        "total": len(image_ids),
        "by_crop": dict(sorted(crops.items())),
        "by_symptom": dict(sorted(symptoms.items())),
        "by_crop_and_symptom": [
            {"crop_code": crop, "symptom_code": symptom, "count": count}
            for (crop, symptom), count in sorted(pairs.items())
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path, help="CSV path relative to data/local/")
    args = parser.parse_args()
    try:
        result = summarize(local_csv_path(args.csv_path, ROOT / "data" / "local"))
    except UnicodeDecodeError:
        print("CSV를 CP949로 읽을 수 없습니다.", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, csv.Error):
        print("CSV 파일을 읽을 수 없습니다.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
