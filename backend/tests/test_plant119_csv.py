import json
import sys
from pathlib import Path

import pytest

from app.knowledge import plant119_csv

HEADER = "이미지번호,작목번호,증상분류번호\r\n"


def test_counts_synthetic_cp949_codes(tmp_path, monkeypatch, capsys):
    local = tmp_path / "data" / "local"
    local.mkdir(parents=True)
    source = local / "synthetic.csv"
    source.write_bytes((HEADER + "901,031,71\r\n902,031,72\r\n903,032,71\r\n").encode("cp949"))
    monkeypatch.setattr(plant119_csv, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["plant119_csv", source.name])

    assert plant119_csv.main() == 0
    assert json.loads(capsys.readouterr().out) == {
        "total": 3,
        "by_crop": {"031": 2, "032": 1},
        "by_symptom": {"71": 2, "72": 1},
        "by_crop_and_symptom": [
            {"crop_code": "031", "symptom_code": "71", "count": 1},
            {"crop_code": "031", "symptom_code": "72", "count": 1},
            {"crop_code": "032", "symptom_code": "71", "count": 1},
        ],
    }


@pytest.mark.parametrize(
    ("content", "encoding", "error"),
    [
        (HEADER + "901,31,71\r\n901,32,72\r\n", "cp949", "중복 이미지번호"),
        (HEADER + "901,31\r\n", "cp949", "열 개수"),
        (HEADER + "901,31,\r\n", "cp949", "비어 있는 번호"),
        (HEADER + "901,31,71\r\n", "utf-8", "CP949"),
        ("이미지번호,작목번호\r\n901,31\r\n", "cp949", "필수 열"),
    ],
)
def test_invalid_csv_has_no_partial_report(tmp_path, monkeypatch, capsys, content, encoding, error):
    local = tmp_path / "data" / "local"
    local.mkdir(parents=True)
    (local / "invalid.csv").write_bytes(content.encode(encoding))
    monkeypatch.setattr(plant119_csv, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["plant119_csv", "invalid.csv"])

    assert plant119_csv.main() == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert error in output.err


def test_path_is_relative_to_local_csv_root(tmp_path):
    assert plant119_csv.local_csv_path(Path("nested/source.csv"), tmp_path) == (
        tmp_path / "nested" / "source.csv"
    )
    for outside in (Path("../outside.csv"), tmp_path / "absolute.csv", Path("not-csv.txt")):
        with pytest.raises(ValueError, match="data/local/"):
            plant119_csv.local_csv_path(outside, tmp_path)
