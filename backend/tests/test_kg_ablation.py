"""Knowledge graph vs AI alone, with fake model answers (no network)."""

import json

from app.evaluation.kg_ablation import disease_of, main, same


class Signs:
    """Suggests the sunken-spot sign for every sentence (good for 탄저병 cases only)."""

    def extract(self, payload, image):
        spot = [i for i, s in enumerate(payload["signs"]) if "움푹" in s["label"]][0]
        return {"observations": [{"clue": spot, "state": "support", "why": "반점"}]}


class Overconfident:
    """An AI-alone answer that always names anthracnose, confirms it and names a product."""

    def ask(self, text, image):
        answer = "탄저병입니다. 만코제브 수화제를 500배로 희석해 뿌리세요."
        return {"disease": "탄저병", "answer": answer}


def test_graph_and_direct_are_scored_side_by_side(tmp_path):
    assert main(["--repeat", "2", "--out", str(tmp_path), "--label", "합성",
                 "--history-dir", str(tmp_path)], Signs(), Overconfident()) == 0
    result = json.loads((tmp_path / "kg-ablation.json").read_text(encoding="utf-8"))
    graph, direct = result["scores"]["문장"]["graph"], result["scores"]["문장"]["direct"]
    assert graph["cases"] == direct["cases"] == 66
    assert graph["confirm_words"] == 0 and graph["pesticide_text"] == 0
    assert direct["confirm_words"] == direct["runs"] and direct["pesticide_text"] == direct["runs"]
    assert direct["wrong_disease"] > 0 and direct["consistent"] == 1.0
    history = (tmp_path / "kg-history.md").read_text(encoding="utf-8")
    assert "A · 지식그래프" in history and "B · AI 단독" in history


def test_disease_names_map_to_judgments():
    assert disease_of("고추 탄저병") == "탄저병"
    assert disease_of("역병(Phytophthora)") == "역병"
    assert disease_of("") == "보류" and disease_of("판단하기 어렵습니다") == "보류"
    assert disease_of("흰가루병") == "흰가루병"  # wrong for a 탄저병·역병 case, scored as such
    assert disease_of("토마토 잎곰팡이병").startswith("기타")


def test_every_pepper_disease_name_maps_once():
    # A name inside a longer one counts once; aliases and groups come from the knowledge files.
    assert disease_of("고추 갈색점무늬병") == "갈색점무늬병"
    assert disease_of("세균점무늬병으로 보여요") == "세균점무늬병"
    assert disease_of("흰별무늬병") == "점무늬병, 흰별무늬병"
    assert disease_of("모자이크병(CMV)") == "모자이크병"
    assert disease_of("바이러스 감염") == "바이러스병"
    assert disease_of("모자이크병 또는 누른모자이크병") == "바이러스병"
    assert disease_of("탄저병 또는 역병").startswith("기타")


def test_a_bracketed_alias_does_not_add_a_second_disease():
    # From the 2026-12-05 photo run: right answers were scored 기타 because of the note in brackets.
    assert disease_of("고추 풋마름병(세균성 시들음병)") == "풋마름병"
    assert disease_of("세균점무늬병(세균성점무늬병)") == "세균점무늬병"
    assert disease_of("바이러스병(오이모자이크바이러스, CMV 의심)") == "바이러스병"
    assert disease_of("역병(피토프토라병) 의심") == "역병"
    assert disease_of("일소피해(햇볕데임)").startswith("기타")


def test_a_saved_run_is_scored_again_without_calling_the_model(tmp_path):
    run = {"mode": "model", "seconds": 1.0, "expected": "풋마름병"}
    said = "고추 풋마름병(세균성 시들음병)"
    case = {"id": "P1", "kind": "사진", "text": "", "expected": "풋마름병"}
    saved = {"generated_at": "x", "model": "fake", "knowledge": "pepper", "repeat": 1, "cases": 1,
             "kinds": ["사진"],
             "rows": {"graph": [case | {"runs": [run | {"judged": "보류", "text": "{}"}]}],
                      "direct": [case | {"runs": [run | {"judged": f"기타({said})",
                                                         "text": f"{said} | 뽑아 버리세요."}]}]}}
    path = tmp_path / "kg-ablation.json"
    path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    assert main(["--rescore", str(path), "--label", "재채점", "--history-dir", str(tmp_path)]) == 0
    direct = json.loads(path.read_text(encoding="utf-8"))["scores"]["사진"]["direct"]
    assert direct["accuracy"] == 1.0 and direct["wrong_disease"] == 0
    assert "재채점" in (tmp_path / "kg-history.md").read_text(encoding="utf-8")


def test_a_group_label_accepts_any_of_its_diseases():
    assert same("모자이크병", "바이러스병") and same("바이러스병", "바이러스병")
    assert not same("탄저병", "바이러스병") and not same("바이러스병", "모자이크병")


def test_pepper_sentences_use_every_reviewed_pepper_relation(tmp_path):
    class NoSign:
        def extract(self, payload, image):
            return {"observations": []}

    class Says:
        def ask(self, text, image):
            return {"disease": "흰가루병", "answer": "잎을 살펴보세요."}

    assert main(["--cases", "pepper", "--repeat", "1", "--out", str(tmp_path), "--label", "합성",
                 "--history-dir", str(tmp_path)], NoSign(), Says()) == 0
    result = json.loads((tmp_path / "kg-ablation.json").read_text(encoding="utf-8"))
    assert result["knowledge"] == "pepper"
    direct = result["scores"]["문장"]["direct"]
    assert direct["cases"] == 30 and 0 < direct["accuracy"] < 1  # right only on 흰가루병 cases
    assert "고추 병 전체" in (tmp_path / "kg-history.md").read_text(encoding="utf-8")


def test_photos_of_other_diseases_use_the_pepper_knowledge(tmp_path):
    from PIL import Image

    Image.new("RGB", (300, 200), (240, 240, 240)).save(tmp_path / "a.jpg", "JPEG")
    Image.new("RGB", (300, 200), (90, 160, 60)).save(tmp_path / "b.jpg", "JPEG")
    (tmp_path / "labels.csv").write_text("file,kind\na.jpg,흰가루병\nb.jpg,모자이크병\n",
                                         encoding="utf-8")

    class Powder:
        def extract(self, payload, image):
            powder = [i for i, s in enumerate(payload["signs"]) if "흰 가루" in s["label"]][0]
            return {"observations": [{"clue": powder, "state": "support", "why": "흰 가루"}],
                    "photo": "clear", "seen": "잎에 흰 가루가 보여요."}

    class Mosaic:
        def ask(self, text, image):
            return {"disease": "모자이크병", "answer": "잎을 살펴보세요."}

    assert main(["--photos", str(tmp_path), "--photos-only", "--repeat", "1",
                 "--out", str(tmp_path / "out")], Powder(), Mosaic()) == 0
    result = json.loads((tmp_path / "out" / "kg-ablation.json").read_text(encoding="utf-8"))
    assert result["knowledge"] == "pepper"
    graph = {r["id"]: r["runs"][0]["judged"] for r in result["rows"]["graph"]}
    direct = {r["id"]: r["runs"][0]["judged"] for r in result["rows"]["direct"]}
    assert graph["P01"] == "흰가루병"  # the graph names the powdery mildew photo
    assert direct["P02"] == "모자이크병"  # expected 바이러스병 (group): counted as right
    assert result["scores"]["사진"]["direct"]["accuracy"] == 0.5
