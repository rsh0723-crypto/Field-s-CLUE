"""Photo evaluation with synthetic images and a fake model: no photos in the repo, no network."""

import csv
import io
import json

from PIL import Image

from app.evaluation.photo_eval import main, prepare

SPOT = "CLUE_FRUIT_SUNKEN_ROUND_SPOT"


class Fake:
    """Answers by image size: 400 px wide = sick fruit, 300 = healthy, 200 = blurry."""

    def __init__(self):
        self.calls = 0

    def extract(self, payload, image):
        self.calls += 1
        width = Image.open(io.BytesIO(__import__("base64").b64decode(image))).width
        spot = [i for i, s in enumerate(payload["signs"]) if "움푹" in s["label"]][0]
        if width == 400:
            return {"observations": [{"clue": spot, "state": "support", "why": "꺼진 자리"}],
                    "photo": "clear", "seen": "열매에 둥글게 꺼진 자리가 보여요."}
        if width == 300:
            return {"observations": [], "photo": "clear", "seen": "매끈한 빨간 열매예요."}
        return {"observations": [], "photo": "unclear", "seen": "흐려요."}


def photo(path, width, gps=True):
    image = Image.new("RGB", (width, 200), (200, 30, 30))
    exif = Image.Exif()
    if gps:
        exif[0x010F] = "PhoneMaker"  # any EXIF tag; must not survive prepare()
    image.save(path, "JPEG", exif=exif)


def test_photo_evaluation_scores_and_keeps_photos_local(tmp_path):
    folder, history = tmp_path / "photos", tmp_path / "docs"
    folder.mkdir()
    history.mkdir()
    for name, width in [("a.jpg", 400), ("b.jpg", 300), ("c.jpg", 200)]:
        photo(folder / name, width)
    assert main(["--dir", str(folder), "--template"]) == 0
    with (folder / "labels.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "kind", "expected_signs", "note"])
        writer.writerows([["a.jpg", "anthracnose", SPOT, ""], ["b.jpg", "healthy", "", ""],
                          ["c.jpg", "unclear", "", ""]])
    assert main(["--dir", str(folder), "--dry-run"]) == 0
    fake = Fake()
    assert main(["--dir", str(folder), "--label", "합성", "--history-dir", str(history)],
                provider=fake) == 0
    assert fake.calls == 3
    result = json.loads((folder / "photo-eval.json").read_text(encoding="utf-8"))
    s = result["scores"]
    assert s["quality_correct"] == 1.0 and s["judgment_as_shipped"] == 1.0
    assert s["sick_found"] == 1.0 and s["healthy_held"] == 1.0 and s["retake_asked"] == 1.0
    assert s["wrong_disease_named"] == 0 and s["sign_recall"] == 1.0
    table = (history / "photo-history.md").read_text(encoding="utf-8")
    assert "| 합성 |" in table
    assert "a.jpg" not in table and "꺼진 자리" not in table   # only totals go to the repo


def test_prepare_drops_metadata_and_fits_the_limit(tmp_path):
    photo(tmp_path / "big.jpg", 4000)
    data = prepare(tmp_path / "big.jpg")
    image = Image.open(io.BytesIO(data))
    assert max(image.size) <= 1600 and not image.getexif()


def test_bad_labels_are_reported(tmp_path):
    photo(tmp_path / "a.jpg", 300)
    (tmp_path / "labels.csv").write_text("file,kind\na.jpg,disease\nmissing.jpg,healthy\n",
                                         encoding="utf-8")
    try:
        main(["--dir", str(tmp_path), "--dry-run"])
    except SystemExit as stop:
        assert "kind" in str(stop) and "missing.jpg" in str(stop)
    else:
        raise AssertionError("bad labels must stop the run")


def test_no_history_when_the_model_never_answered(tmp_path, capsys):
    from app.agent.provider import ProviderError

    class Down:
        def extract(self, payload, image):
            raise ProviderError("x", "HTTP 400: Invalid schema")

    folder, history = tmp_path / "photos", tmp_path / "docs"
    folder.mkdir()
    history.mkdir()
    photo(folder / "a.jpg", 300)
    (folder / "labels.csv").write_text("file,kind\na.jpg,healthy\n", encoding="utf-8")
    assert main(["--dir", str(folder), "--label", "x", "--history-dir", str(history)],
                provider=Down()) == 1
    assert "HTTP 400: Invalid schema" in capsys.readouterr().out
    assert not (history / "photo-history.md").exists()


def test_photo_schema_is_strict_compatible():
    from app.agent.symptoms import photo_schema
    schema = photo_schema()
    assert schema["required"] == ["observations", "photo", "seen"]
    assert all("default" not in field for field in schema["properties"].values())


def test_http_error_detail_hides_key_like_text():
    from email.message import Message
    from urllib.error import HTTPError

    from app.agent.provider import _http_detail
    body = b'{"error": {"message": "Incorrect API key provided: sk-abc123***xyz."}}'
    error = HTTPError("u", 401, "x", Message(), io.BytesIO(body))
    detail = _http_detail(error)
    assert detail.startswith("HTTP 401") and "sk-" not in detail
