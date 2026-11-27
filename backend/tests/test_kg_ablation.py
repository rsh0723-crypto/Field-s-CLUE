"""Knowledge graph vs AI alone, with fake model answers (no network)."""

import json

from app.evaluation.kg_ablation import disease_of, main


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
    assert disease_of("흰가루병").startswith("기타")
