"""Suggestion refinements for the symptom check (evaluation variant v1).

These only change which signs are *suggested*; the person still confirms each one and the rule
engine still decides. Nothing here is reviewed knowledge and nothing is used for judgement.

- Everyday wording: operator-written phrase patterns that point to a reviewed sign, so a
  beginner's words ("쑥 꺼진 자국") reach the same sign as the official wording ("움푹 들어간
  원형 반점"). Written from the official sign labels and the dev cases (docs/evaluation).
- Other crop: a description about another crop (and not 고추) gets no pepper signs.
- Colour conflict: the two spore-mass signs differ by colour (white vs orange); a sign whose
  colour is contradicted by the description is dropped.
- Leaf conflict: the reviewed signs are on fruit, stem base or the whole plant. When the
  description talks about leaves and not about the sign's part, that sign is dropped.
"""

import re

# All groups of a pattern must appear in the description (any order).
EVERYDAY: dict[str, list[list[str]]] = {
    "CLUE_FRUIT_SUNKEN_ROUND_SPOT": [
        [r"움푹|꺼진|꺼졌|쑥\s?꺼|들어간|들어갔|패인|패였|패여|함몰|오목|내려앉|쏙\s?들어"],
    ],
    "CLUE_FRUIT_CONCENTRIC_RINGS": [
        [r"겹무늬|동심원|나이테|과녁|겹겹|여러\s?겹|둥근\s?띠|테두리.{0,4}겹"],
    ],
    "CLUE_FRUIT_SPORE_MASS": [
        [r"주황|살구|담황|노르스름|누르스름|연분홍|분홍|오렌지",
         r"가루|덩어리|점액|포자|뭉쳐|뭉친|진물"],
    ],
    "CLUE_STEM_BASE_DARK_ROT": [
        [r"밑동|지제부|땅.{0,6}(가까운|닿은|닿는|바로\s?위)|흙.{0,4}닿|줄기\s?(아래|밑)|뿌리\s?쪽\s?줄기",
         r"썩|물러|물렁|짓물|무너|문드러"],
    ],
    "CLUE_WHOLE_PLANT_WILT": [
        [r"포기|그루|전체|통째|통으로|식물",
         r"시들|시드|처져|처지|말라|말랐|죽었|죽어|고개를\s?숙|축\s?늘어"],
    ],
    "CLUE_STEM_INNER_BROWN_ROT": [
        [r"줄기|껍질", r"속|안쪽|내부", r"갈색|밤색|암갈|변했|썩"],
    ],
    "CLUE_WHITE_SPORE_MASS": [
        [r"하얀|흰|흰색|하얗", r"곰팡이|포자|솜털|솜\s?같|균사"],
    ],
}

# Which part each sign is on, in the words a person would use.
FRUIT = r"열매|과실|과일|껍질|표면|풋고추|고추(?!\s*(잎|줄기|밑동|뿌리|포기|모종|그루))"
PARTS: dict[str, str] = {
    "CLUE_FRUIT_SUNKEN_ROUND_SPOT": FRUIT,
    "CLUE_FRUIT_CONCENTRIC_RINGS": FRUIT,
    "CLUE_FRUIT_SPORE_MASS": FRUIT + r"|패인|꺼진",
    "CLUE_STEM_BASE_DARK_ROT": r"줄기|밑동|땅|흙|뿌리|지제부",
    "CLUE_WHOLE_PLANT_WILT": r"포기|그루|전체|통째|식물",
    "CLUE_STEM_INNER_BROWN_ROT": r"줄기|껍질",
    "CLUE_WHITE_SPORE_MASS": r"줄기|밑동|썩|물러|무른",
}
LEAF = re.compile(r"잎")
# Other crops, as a word (not inside a longer word); 가지 also means 'branch', so only when
# 고추 is not mentioned at all.
OTHER_CROP = re.compile(
    r"(?<![가-힣])(고추|토마토|방울토마토|오이|가지|배추|수박|참외|딸기|감자|고구마|호박|양파|마늘|"
    r"파프리카|피망|상추|무|당근|사과|포도|콩|옥수수|벼)(?=$|[^가-힣]|[은는이가을를의에도만])"
)
# Shown with the farm's own crop, so nothing here is tied to one crop (MVP: 고추).
OTHER_CROP_NOTE = (
    "이 밭 작물({crop})이 아닌 작물 이야기 같아요. 지금은 {crop} 단서만 확인할 수 있어요."
)


def other_crop(text: str, crop: str = "고추") -> str | None:
    if crop in text:
        return None
    found = OTHER_CROP.search(text)
    return found.group(1) if found and found.group(1) != crop else None


# Written when only anthracnose and blight were reviewed (2026-11-26). Since 0006 other diseases
# share the everyday words, so a pattern stays quiet when the text names another disease's sign:
# white mold with black lumps (균핵병) or at the fruit stem end (꼭지썩음병) is not blight's
# white spore mass (evaluation P23·P24, 2026-12-03).
NOT_EVERYDAY: dict[str, str] = {
    "CLUE_WHITE_SPORE_MASS": r"검은\s?(덩어리|알갱이)|균핵|꼭지|곰팡이\s?실",
}


def everyday_suggest(text: str, sign_ids: set[str]) -> list[str]:
    return [
        sign for sign, patterns in EVERYDAY.items()
        if sign in sign_ids and any(all(re.search(p, text) for p in groups) for groups in patterns)
        and not (sign in NOT_EVERYDAY and re.search(NOT_EVERYDAY[sign], text))
    ]


WHITE = r"하얀|흰|하얗"
ORANGE = r"주황|살구|담황|노르스름|누르스름|분홍|오렌지"
COLOUR = {"CLUE_WHITE_SPORE_MASS": (WHITE, ORANGE), "CLUE_FRUIT_SPORE_MASS": (ORANGE, WHITE)}


def colour_conflict(text: str, sign_id: str) -> bool:
    """True when the spore mass colour said is the other one (white vs orange) and not this."""
    if sign_id not in COLOUR:
        return False
    mine, other = COLOUR[sign_id]
    return re.search(other, text) is not None and re.search(mine, text) is None


def part_conflict(text: str, sign_id: str) -> bool:
    """True when the text is about leaves and never names this sign's part."""
    part = PARTS.get(sign_id)
    if part is None or not LEAF.search(text):
        return False
    without_leaf = re.sub(r"(고추\s*)?[가-힣]*잎[가-힣]*", " ", text)
    return re.search(part, without_leaf) is None
