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
    for quality in ("unclear", "not_crop"):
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
    for text in ("과실에 병반이 있어요.", "병든 열매가 보여요.", "병들어 시든 포기예요.",
                 "잎 병점의 가운데가 희어요.", "병징이 줄기에 보여요."):
        clear = Photo({"observations": [{"clue": 0, "state": "support", "why": "병반이 보여요"}],
                       "photo": "clear", "seen": text})
        assert suggest("", SIGNS, clear, image=b"\xff\xd8x")["mode"] == "model"
    for text in ("탄저병 같아요.", "역병이 의심돼요.", "병이 생겼어요.", "점무늬병이에요."):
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


def test_same_crop_names_and_branch_are_not_other_crops():
    # 피망·파프리카 are the same species (the official 궤양병 text names 피망 fruit).
    assert other_crop("피망 열매에 하얀 돌기가 생겼어요") is None
    assert other_crop("파프리카 잎이 쪼그라들어요") is None
    # 가지 is a branch unless a crop word follows it.
    assert other_crop("가지가 꽃잎 붙은 데서부터 썩어요") is None
    assert other_crop("가지 모종이 쓰러졌어요") == "가지"
    assert other_crop("오이 잎에 흰 가루") == "오이"


def test_a_sign_needs_its_own_feature_in_the_text():
    from app.agent.symptom_filters import lacks_evidence

    above, dots = "CLUE_ABOVEGROUND_WILT_POOR_GROWTH", "CLUE_FRUIT_BLACK_DOTS_WHITE_LESION"
    assert lacks_evidence("고추가 잘 자라고 열매도 깨끗해요", above)
    assert lacks_evidence("모종이 쓰러져 말라 죽어요", above)
    assert not lacks_evidence("윗부분이 시들고 통 크지 않아요", above)
    assert lacks_evidence("열매 끝이 검게 말라 들어갔어요", dots)          # no white lesion
    assert not lacks_evidence("열매에 검은 점이 생겨 하얀 병반이 됐어요", dots)
    assert lacks_evidence("잎 뒷면에 진딧물이 많아요", "CLUE_LEAF_WHITE_POWDER")
    assert lacks_evidence("잎에 별가루를 뿌린 듯한 점", "CLUE_LEAF_WHITE_POWDER")
    assert not lacks_evidence("잎 뒤에 흰 가루가 묻었어요", "CLUE_LEAF_WHITE_POWDER")
    # 줄기 속(풋마름병) vs 껍질 안쪽(역병)
    assert lacks_evidence("껍질 벗긴 줄기 속이 갈색이에요", "CLUE_STEM_INSIDE_BROWN")
    assert lacks_evidence("자른 줄기 속이 갈색이에요", "CLUE_STEM_INNER_BROWN_ROT")
    assert lacks_evidence("열매가 물러 썩어요", "CLUE_FRUIT_SOFT_ROT_ODOR")  # no smell
    assert lacks_evidence("열매가 물러 썩어요", "CLUE_FRUIT_GRAY_ROT_FROM_FLOWER")  # no flower
    assert not lacks_evidence("아무 문장", "CLUE_WHOLE_PLANT_WILT")        # not listed: kept


ABOVE, MOLD = "CLUE_ABOVEGROUND_WILT_POOR_GROWTH", "CLUE_GRAY_MOLD"
ALL = SIGNS + [{"id": ABOVE, "label": "지상부가 시들고 잘 자라지 않음"},
               {"id": MOLD, "label": "썩은 부위에 잿빛 곰팡이가 많이 생김"}]


class Says:
    def __init__(self, *picks):
        self.picks = picks

    def extract(self, payload, image):
        return {"observations": [{"clue": n, "state": "support", "why": "보여요"}
                                 for n in self.picks]}


def test_model_picks_without_the_feature_are_dropped_and_everyday_words_added():
    # The model picks 'poor growth' (6) for a healthy plant: dropped, nothing else.
    out = suggest("고추가 잘 자라고 열매도 깨끗해요", ALL, Says(6))
    assert out["mode"] == "model" and out["suggestions"] == []
    # The model picks only the gray mold (7); the sunken spot comes from everyday wording.
    out = suggest("열매에 쑥 꺼진 자리가 있고 잿빛 곰팡이가 폈어요", ALL, Says(7))
    picked = {s["clue_id"]: s["why"] for s in out["suggestions"]}
    assert set(picked) == {MOLD, SPOT} and "일상 표현" in picked[SPOT]


def test_everyday_words_of_the_other_pepper_diseases():
    from app.agent.symptom_filters import EVERYDAY, everyday_suggest

    every = set(EVERYDAY)
    said = {
        "모판 어린 모가 잘록하게 넘어져요": "CLUE_SEEDLING_DAMPING_OFF",
        "줄기를 자르니 우유 같은 물이 나와요": "CLUE_STEM_CUT_WHITE_OOZE",
        "잎은 파란데 한낮에 축 처져요": "CLUE_GREEN_WILT",
        "새잎이 고사리처럼 생겼어요": "CLUE_NEW_LEAF_NARROW_FERN",
        "줄기에 쥐똥 같은 게 붙었어요": "CLUE_BLACK_SCLEROTIA",
    }
    for text, sign in said.items():
        assert sign in everyday_suggest(text, every), text
    # Look-alike wording stays apart: a leaf with brown rings is not the fruit's rings,
    # and a top part wilting is not the whole plant.
    assert "CLUE_FRUIT_CONCENTRIC_RINGS" not in [
        s for s in everyday_suggest("잎에 갈색 겹무늬가 생겼어요", every)
        if not part_conflict("잎에 갈색 겹무늬가 생겼어요", s)]
    assert "CLUE_WHOLE_PLANT_WILT" not in everyday_suggest("포기 윗부분만 시들어요", every)
