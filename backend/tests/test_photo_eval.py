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


def test_reasoning_models_get_effort_and_room_and_usage_is_kept(monkeypatch):
    from app.agent import provider as transport
    from app.agent.symptoms import OpenAISymptomProvider

    seen = []

    def answer(status="completed", extra=None):
        text = json.dumps({"observations": [], "photo": "clear", "seen": "빨간 열매"})
        body = {"status": status, "usage": {"input_tokens": 1200, "output_tokens": 640,
                                            "output_tokens_details": {"reasoning_tokens": 500}},
                "output": [{"type": "message",
                            "content": [{"type": "output_text", "text": text}]}]}
        return json.dumps(body | (extra or {})).encode()

    class Opener:
        def __init__(self, data):
            self.data = data

        def open(self, request, timeout):
            seen.append((json.loads(request.data), timeout))
            return io.BytesIO(self.data)

    monkeypatch.setattr(transport, "build_opener", lambda handler: Opener(answer()))
    model = OpenAISymptomProvider("k", "gpt-4o-mini", vision_model="gpt-5.4-mini")
    model.extract({"description": "", "signs": []}, "AAAA")
    body, timeout = seen[-1]
    assert body["model"] == "gpt-5.4-mini" and body["reasoning"] == {"effort": "low"}
    assert body["max_output_tokens"] >= 3000 and timeout == 45
    assert model.last_usage == {"model": "gpt-5.4-mini", "input_tokens": 1200,
                                "output_tokens": 640, "reasoning_tokens": 500}
    model.extract({"description": "글", "signs": []}, None)  # text stays on the main model
    assert seen[-1][0]["model"] == "gpt-4o-mini" and "reasoning" not in seen[-1][0]

    cut = answer("incomplete", {"incomplete_details": {"reason": "max_output_tokens"}})
    monkeypatch.setattr(transport, "build_opener", lambda handler: Opener(cut))
    try:
        model.extract({"description": "", "signs": []}, "AAAA")
    except transport.ProviderError as error:
        assert "max_output_tokens" in error.detail
    else:
        raise AssertionError("an incomplete answer must fail with its reason")


class FakeLeaf:
    """500 px = white powder on a leaf, 600 px = mosaic on a leaf."""

    def extract(self, payload, image):
        width = Image.open(io.BytesIO(__import__("base64").b64decode(image))).width
        word = "흰 가루" if width == 500 else "모자이크"
        sign = [i for i, s in enumerate(payload["signs"]) if word in s["label"]][0]
        return {"observations": [{"clue": sign, "state": "support", "why": word}],
                "photo": "clear", "seen": f"잎에 {word}가 보여요."}


def test_any_pepper_disease_name_is_a_kind_and_uses_every_pepper_relation(tmp_path):
    folder, history = tmp_path / "photos", tmp_path / "docs"
    folder.mkdir()
    history.mkdir()
    photo(folder / "powder.jpg", 500)
    photo(folder / "mosaic.jpg", 600)
    with (folder / "labels.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["file", "kind", "expected_signs", "note"])
        writer.writerows([["powder.jpg", "흰가루병", "CLUE_LEAF_WHITE_POWDER", ""],
                          ["mosaic.jpg", "모자이크병", "CLUE_LEAF_MOSAIC", ""]])
    assert main(["--dir", str(folder), "--dry-run"]) == 0
    assert main(["--dir", str(folder), "--label", "합성 병 전체", "--history-dir", str(history)],
                provider=FakeLeaf()) == 0
    result = json.loads((folder / "photo-eval.json").read_text(encoding="utf-8"))
    assert result["cases"] == "pepper"
    rows = {r["file"]: r for r in result["rows"]}
    assert rows["powder.jpg"]["expected_judgment"] == rows["powder.jpg"]["judged"] == "흰가루병"
    # A virus member's photo expects the group verdict.
    assert rows["mosaic.jpg"]["expected_judgment"] == rows["mosaic.jpg"]["judged"] == "바이러스병"
    assert result["scores"]["sick_found"] == 1.0
    assert '"cases": "pepper"' in (history / "photo-history.jsonl").read_text(encoding="utf-8")


def test_a_disease_of_the_labelled_group_counts_as_a_match():
    from app.evaluation.photo_eval import matches

    assert matches({"judged": "모자이크병", "expected_judgment": "바이러스병"})
    assert matches({"judged": "바이러스병", "expected_judgment": "바이러스병"})
    assert not matches({"judged": "흰가루병", "expected_judgment": "바이러스병"})
    assert not matches({"judged": "보류", "expected_judgment": "바이러스병"})
