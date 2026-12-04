"""Suggestion refinements (v1): everyday wording, other crop, leaf and colour conflicts."""

from app.agent.symptom_filters import colour_conflict, everyday_suggest, other_crop, part_conflict
from app.agent.symptoms import suggest

SPOT, RINGS, ORANGE = ("CLUE_FRUIT_SUNKEN_ROUND_SPOT", "CLUE_FRUIT_CONCENTRIC_RINGS",
                       "CLUE_FRUIT_SPORE_MASS")
BASE, WILT, WHITE = "CLUE_STEM_BASE_DARK_ROT", "CLUE_WHOLE_PLANT_WILT", "CLUE_WHITE_SPORE_MASS"
SIGNS = [{"id": i, "label": label} for i, label in [
    (SPOT, "약간 움푹 들어간 원형 반점"), (RINGS, "겹무늬 병반"), (ORANGE, "담황색 포자덩어리"),
    (BASE, "지제부 줄기의 짙은 회갈색 부패"), (WILT, "포기 전체 시듦"), (WHITE, "흰색 포자덩어리"),
]]


def ids(text, **kw):
    return {s["clue_id"] for s in suggest(text, SIGNS, **kw)["suggestions"]}


def test_everyday_words_reach_the_reviewed_sign():
    assert everyday_suggest("빨간 고추에 동그랗게 쑥 꺼진 자국", {SPOT}) == [SPOT]
    assert everyday_suggest("밑동이 거무스름하게 물러졌어요", {BASE}) == [BASE]
    assert everyday_suggest("밑동이 검어요", {BASE}) == []          # no rot word
    assert everyday_suggest("고추가 과녁 무늬", {SPOT}) == []      # only listed signs
    assert ids("열매가 오목하게 들어갔어요") == {SPOT}


def test_other_crop_gets_no_pepper_signs():
    assert other_crop("토마토 잎에 갈색 점") == "토마토"
    assert other_crop("가지 열매에 움푹한 점") == "가지"
    assert other_crop("고추 가지가 부러졌어요") is None
    out = suggest("오이 줄기 밑동이 검게 썩었어요", SIGNS)
    assert out["suggestions"] == [] and "고추" in out["note"]


def test_other_crop_note_names_the_farms_own_crop():
    # The farm's crop decides what counts as "other"; nothing is fixed to 고추.
    assert other_crop("오이 잎이 노래요", crop="오이") is None
    assert other_crop("고추 잎이 노래요", crop="오이") == "고추"
    out = suggest("토마토 잎에 갈색 점", SIGNS, crop="오이")
    assert out["suggestions"] == []
    assert "이 밭 작물(오이)" in out["note"] and "고추" not in out["note"]


def test_leaf_and_colour_conflicts():
    assert part_conflict("잎에 흰 곰팡이 같은 게 있어요", WHITE)
    assert not part_conflict("썩은 줄기에 흰 곰팡이", WHITE)
    assert not part_conflict("열매에 움푹한 반점", SPOT)              # no leaf: kept
    assert part_conflict("고추 잎에 움푹한 자국", SPOT)
    assert colour_conflict("담황색 포자 덩어리", WHITE)
    assert not colour_conflict("하얀 포자 덩어리", WHITE)
    assert ids("병반에 담황색 포자덩어리가 보여요") == {ORANGE}


def test_image_skips_the_text_filters():
    class Seen:
        def extract(self, payload, image):
            return {"observations": [{"clue": 0, "state": "support", "why": "사진에 보여요"}]}
    found = suggest("잎 사진이에요", SIGNS, Seen(), image=b"\xff\xd8x")
    assert found["mode"] == "model"
    assert {s["clue_id"] for s in found["suggestions"]} == {SPOT}


class Photo:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def extract(self, payload, image):
        self.calls.append(image)
        return self.answer


def test_photo_only_check_reports_what_is_visible():
    ok = Photo({"observations": [{"clue": 0, "state": "support",
                                  "why": "열매에 꺼진 자리가 보여요"}],
                "photo": "clear", "seen": "빨간 고추 열매에 둥글게 꺼진 자리가 두 곳 보여요."})
    out = suggest("", SIGNS, ok, image=b"\xff\xd8x")
    assert out["mode"] == "model" and out["photo"]["quality"] == "clear"
    assert [s["clue_id"] for s in out["suggestions"]] == [SPOT] and out["note"] is None
    assert ok.calls and ok.calls[0]  # the photo was sent (base64)


def test_unclear_or_other_photo_asks_for_a_new_one():
    for quality in ("unclear", "not_pepper"):
        bad = Photo({"observations": [{"clue": 0, "state": "support", "why": "보여요"}],
                     "photo": quality, "seen": "잘 보이지 않아요."})
        out = suggest("", SIGNS, bad, image=b"\xff\xd8x")
        assert out["suggestions"] == [] and out["photo"]["quality"] == quality
        assert "찍어 주세요" in out["note"]


def test_photo_description_cannot_name_a_disease():
    named = Photo({"observations": [], "photo": "clear", "seen": "탄저병 같은 무늬예요."})
    out = suggest("", SIGNS, named, image=b"\xff\xd8x")
    assert out["mode"] == "rules" and out["photo"] is None


def test_photo_without_model_says_so():
    out = suggest("", SIGNS, None, image=b"\xff\xd8x")
    assert out["mode"] == "rules" and "문장" in out["note"]


def test_lesion_words_are_not_disease_names():
    for text in ("과실에 병반이 있어요.", "병든 열매가 보여요.", "병들어 시든 포기예요."):
        clear = Photo({"observations": [{"clue": 0, "state": "support", "why": "병반이 보여요"}],
                       "photo": "clear", "seen": text})
        assert suggest("", SIGNS, clear, image=b"\xff\xd8x")["mode"] == "model"
    for text in ("탄저병 같아요.", "역병이 의심돼요.", "병이 생겼어요."):
        named = Photo({"observations": [], "photo": "clear", "seen": text})
        assert suggest("", SIGNS, named, image=b"\xff\xd8x")["mode"] == "rules"
        assert "병명" in named.last_reject


def test_signs_the_model_described_but_did_not_mark_are_suggested():
    said = Photo({"observations": [], "photo": "clear",
                  "seen": "땅 가까운 줄기가 짙은 회갈색으로 썩어가고 있음."})
    out = suggest("", SIGNS, said, image=b"\xff\xd8x")
    assert [s["clue_id"] for s in out["suggestions"]] == [BASE]
    assert out["suggestions"][0]["why"].startswith("AI가 사진에서 본 문장")
    wilt = Photo({"observations": [], "photo": "clear", "seen": "식물이 마르고 시들어 있다."})
    assert [s["clue_id"] for s in suggest("", SIGNS, wilt, image=b"\xff\xd8x")["suggestions"]] \
        == [WILT]
    plain = Photo({"observations": [], "photo": "clear", "seen": "붉은 고추가 잘 익었다."})
    assert suggest("", SIGNS, plain, image=b"\xff\xd8x")["suggestions"] == []
    leaf = Photo({"observations": [], "photo": "clear", "seen": "잎에 흰 곰팡이 같은 게 있다."})
    assert suggest("", SIGNS, leaf, image=b"\xff\xd8x")["suggestions"] == []


def test_unsure_or_negative_descriptions_add_no_sign():
    for seen in ("줄기가 짙은 회갈색인데 썩었는지 확실하지 않음.",
                 "땅 가까운 줄기가 썩은 흔적은 없다.",
                 "식물이 시든 것 같기도 하지만 불분명하다."):
        unsure = Photo({"observations": [], "photo": "clear", "seen": seen})
        assert suggest("", SIGNS, unsure, image=b"\xff\xd8x")["suggestions"] == []
    marked_unknown = Photo({"observations": [{"clue": 3, "state": "unknown", "why": "애매함"}],
                            "photo": "clear",
                            "seen": "땅 가까운 줄기가 짙은 회갈색으로 썩어 있다."})
    out = suggest("", SIGNS, marked_unknown, image=b"\xff\xd8x")["suggestions"]
    # The model's 'unknown' is kept; the description does not turn it into 'support'.
    assert [(s["clue_id"], s["state"]) for s in out] == [(BASE, "unknown")]


def test_white_mold_of_other_diseases_is_not_blight_spore_mass():
    from app.agent.symptom_filters import everyday_suggest

    signs = {"CLUE_WHITE_SPORE_MASS"}
    assert everyday_suggest("썩은 줄기에 하얀 곰팡이가 폈어요", signs) == ["CLUE_WHITE_SPORE_MASS"]
    assert everyday_suggest("줄기에 흰 곰팡이가 자라고 검은 덩어리가 생겼어요", signs) == []
    assert everyday_suggest("열매 꼭지부터 썩고 하얀 곰팡이실이 자라요", signs) == []
