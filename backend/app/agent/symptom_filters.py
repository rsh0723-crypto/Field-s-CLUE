"""Suggestion refinements for the symptom check (evaluation variant v1).

These only change which signs are *suggested*; the person still confirms each one and the rule
engine still decides. Nothing here is reviewed knowledge and nothing is used for judgement.

- Everyday wording: operator-written phrase patterns that point to a reviewed sign, so a
  beginner's words ("쑥 꺼진 자국") reach the same sign as the official wording ("움푹 들어간
  원형 반점"). Written from the official sign labels and the dev cases (docs/evaluation).
- Other crop: a description about another crop (and not 고추) gets no pepper signs.
- Colour conflict: the two spore-mass signs differ by colour (white vs orange); a sign whose
  colour is contradicted by the description is dropped.
- Leaf conflict: a fruit or stem sign is dropped when the description talks about leaves and
  never about that sign's part.
- Key words (EVIDENCE, since 0006): each sign's own distinguishing feature (colour, shape,
  place, smell). A typed description that never says it does not keep the sign, whoever
  suggested it (model or wording overlap). Written from the official sign labels; checked
  against the expected signs of every evaluation set (none may be dropped).
"""

import re

BLACK = r"검|까맣|까만|까매|거뭇|거무|시커|새까|흑"
BROWN = r"갈색|밤색|암갈|진갈|흑갈|고동"
DARK = BLACK + r"|짙은|진한|" + BROWN + r"|회갈"
WHITE_WORD = r"흰|하얀|하얗|희고|희게|하얘|백색|뽀얀|뽀얗|우윳빛"
YELLOW = r"노란|노랗|노래|누런|누렇|누래|황색"
ROT = r"썩|물러|무르|무른|물렁|짓물|문드러|흐물"
WILT = r"시들|시드|시든|처지|처져|처진|늘어|고개를\s?숙"
POOR_GROWTH = (r"(안|못|덜)\s?자라|자라지\s?(않|못)|자라질\s?않|더디|크지\s?(않|못)|(안|못)\s?커"
               r"|생육.{0,4}(나쁘|불량|떨어)|성장.{0,4}(멈|더디|나쁘)")
BLACK_MOLD = (r"(검|까맣|까만|까매|거뭇|시커)[가-힣]{0,3}\s?곰팡이"
              r"|곰팡이(가|는|로)?\s?(검|까맣|까만|시커)")
POWDER = r"(?<!별)가루(?!\s?(는|가)?\s?아니)|분말"

# All groups of a pattern must appear in the description (any order).
EVERYDAY: dict[str, list[list[str]]] = {
    "CLUE_FRUIT_SUNKEN_ROUND_SPOT": [
        [r"움푹|꺼진|꺼졌|쑥\s?꺼|들어간|들어갔|패인|패였|패여|함몰|오목|내려앉|쏙\s?들어"],
    ],
    "CLUE_FRUIT_CONCENTRIC_RINGS": [
        [r"겹무늬|동심원|나이테|과녁|겹겹|여러\s?겹|둥근\s?띠|테두리.{0,4}겹"],
    ],
    "CLUE_FRUIT_SPORE_MASS": [
        [r"주황|살구|담황|황갈|노란\s?갈색|노르스름|누르스름|연분홍|분홍|오렌지",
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
    # 껍질 안쪽(역병) vs 줄기 속(풋마름병, since 0006): "속" alone is the other sign.
    "CLUE_STEM_INNER_BROWN_ROT": [
        [r"껍질", r"속|안쪽|내부|벗기|벗겨", r"갈색|밤색|암갈|변했|썩"],
        [r"줄기", r"안쪽|내부", r"갈색|밤색|암갈|변했|썩"],
    ],
    "CLUE_WHITE_SPORE_MASS": [
        [r"하얀|흰|흰색|하얗", r"곰팡이|포자|솜털|솜\s?같|균사"],
    ],
    # Signs of the other pepper diseases (0006), from their official labels (2026-12-04).
    "CLUE_ABOVEGROUND_WILT_POOR_GROWTH": [[WILT, POOR_GROWTH]],
    "CLUE_BLACK_SCLEROTIA": [[r"쥐똥|균핵"], [BLACK, r"덩어리"]],
    "CLUE_BLACK_SPORANGIA": [[BLACK, r"알갱이|알맹이"]],
    "CLUE_FRUIT_BLACK_DOTS_WHITE_LESION": [
        [BLACK, r"점", WHITE_WORD, r"병반|반점|번져|번졌|커져|커졌"],
    ],
    "CLUE_FRUIT_BLACK_MOLD_IN_LESION": [[BLACK_MOLD]],
    "CLUE_FRUIT_GRAY_ROT_FROM_FLOWER": [[r"꽃", ROT, r"열매|과실|고추"]],
    "CLUE_FRUIT_LESION_DARK_RIM": [[r"테두리|가장자리|둘레", DARK, r"병반|반점"]],
    "CLUE_FRUIT_PEPPER_BIRDS_EYE": [[r"새\s?눈", r"돌기|돌출|볼록|솟", WHITE_WORD]],
    "CLUE_FRUIT_RING_SPOT_DEFORM": [[r"고리"], [r"열매|과실|고추", r"비뚤|일그러|기형|뒤틀"]],
    "CLUE_FRUIT_SHRIVEL": [[r"쭈그러|쭈글|쪼글|쭈굴|쪼그라", r"열매|과실|고추"]],
    "CLUE_FRUIT_SOFT_ROT_ODOR": [[r"냄새|악취|고약|구린", ROT], [r"흐물", r"비었|텅"]],
    "CLUE_FRUIT_STEM_END_ROT": [[r"꼭지", ROT]],
    "CLUE_GRAY_MOLD": [[r"회색|잿빛|쥐색", r"곰팡이"]],
    "CLUE_GREEN_WILT": [[r"푸른|파란|파랗|초록|녹색", WILT]],
    "CLUE_LEAF_BLISTER_WHITE_SPOT": [[r"물집", WHITE_WORD]],
    "CLUE_LEAF_BROWN_FALL": [[r"잎", BROWN, r"떨어|우수수|낙엽"]],
    "CLUE_LEAF_DARK_CONCENTRIC_LESION": [[r"잎", r"겹|동심원|나이테|과녁"]],
    "CLUE_LEAF_FROG_EYE": [[r"개구리"], [r"눈동자"]],
    "CLUE_LEAF_IRREGULAR_WHITE_SPOT": [
        [WHITE_WORD, r"반점|얼룩", r"불규칙|부정형|제각각|들쭉|일정하지|삐뚤"],
    ],
    "CLUE_LEAF_MOSAIC": [[r"모자이크|얼룩덜룩|알록달록"]],
    "CLUE_LEAF_SHRINK": [[r"잎", r"쪼그라|쭈그러|오그라|쪼글|쭈글|위축|오글"]],
    "CLUE_LEAF_SMALL_BROWN_SPOTS": [[r"잎", BROWN, r"작은|자잘|조그만|깨알", r"점"]],
    "CLUE_LEAF_SPOT_WHITE_CENTER_DARK_EDGE": [
        [r"가운데|중앙", WHITE_WORD, r"가장자리|테두리|둘레", DARK],
    ],
    "CLUE_LEAF_UNDERSIDE_SCAB": [[r"더뎅이|딱지"]],
    "CLUE_LEAF_VEIN_CLEARING": [[r"잎맥|엽맥", r"투명|비쳐|비치"]],
    "CLUE_LEAF_WHITE_DOT_TO_BROWN_RING": [
        [WHITE_WORD, r"점", BROWN, r"커지|커졌|커져|번지|번져|번졌|변하|변해|변했"],
    ],
    "CLUE_LEAF_WHITE_POWDER": [[WHITE_WORD + r"|밀가루", POWDER]],
    "CLUE_LEAF_WHITE_STAR_SPOTS": [[r"별(?!로)", r"점"]],
    "CLUE_LEAF_YELLOW_DROP_BOTTOM": [[YELLOW, r"아래|아랫|밑", r"떨어|낙엽"]],
    "CLUE_LESION_BLACK_DOTS_HOLES": [[BLACK, r"점", r"구멍|찢어|찢"]],
    "CLUE_LOWER_LEAF_WILT_SLOW": [[r"아래|아랫|밑", r"잎", WILT]],
    "CLUE_NEW_LEAF_NARROW_FERN": [
        [r"고사리"], [r"새\s?잎|새로\s?(나온|난)\s?잎", r"좁|가늘|실처럼"],
    ],
    "CLUE_ROOT_BURNT_BLACK": [[r"뿌리|땅가|땅\s?가|밑동", r"불에|그을|타\s?버|탄\s?(것|듯)|숯"]],
    "CLUE_SEEDLING_DAMPING_OFF": [[r"모종|어린\s?모|육묘|모판|떡잎|묘목", r"쓰러|잘록|넘어"]],
    "CLUE_SHOOT_SHRINK_NECROSIS": [
        [r"새순|순\s?끝|생장점|끝순", BLACK + r"|죽|괴사|쪼그라|오그라"],
    ],
    "CLUE_SPOT_YELLOW_HALO": [[YELLOW, r"테|둘레|주위|둘러", r"점"]],
    "CLUE_STEM_CUT_WHITE_OOZE": [
        [r"잘라|자른|자르", r"우유|우윳|뿌연|뿌옇|하얀\s?물|흰\s?물|세균액"],
    ],
    "CLUE_STEM_GIRDLE_ROT": [[r"빙\s?둘러|둘러\s?가며|돌아가며|한\s?바퀴", ROT]],
    "CLUE_STEM_INSIDE_BROWN": [[r"^(?!.*껍질)", r"줄기", r"속", BROWN]],
    "CLUE_STEM_WHITE_MYCELIUM": [[r"줄기|밑동|땅", WHITE_WORD, r"곰팡이|균사|솜"]],
}

# A sign's own feature: without it a typed description does not keep the sign (see module doc).
# Signs of the first two diseases rely on the leaf and colour conflicts and are not listed,
# except where a new disease shares their words (stem inside vs stem base).
EVIDENCE: dict[str, list[str]] = {
    "CLUE_ABOVEGROUND_WILT_POOR_GROWTH": [POOR_GROWTH + r"|작아|왜소"],
    "CLUE_BLACK_SCLEROTIA": [r"덩어리|균핵|쥐똥|콩알"],
    "CLUE_BLACK_SPORANGIA": [r"알갱이|알맹이|좁쌀|입자", BLACK],
    "CLUE_FRUIT_BLACK_DOTS_WHITE_LESION": [BLACK, WHITE_WORD],
    "CLUE_FRUIT_BLACK_MOLD_IN_LESION": [BLACK_MOLD],
    "CLUE_FRUIT_GRAY_ROT_FROM_FLOWER": [r"꽃"],
    "CLUE_FRUIT_LESION_DARK_RIM": [r"테두리|가장자리|둘레|테가|언저리", DARK],
    "CLUE_FRUIT_PEPPER_BIRDS_EYE": [r"새\s?눈|돌기|돌출|볼록|솟"],
    "CLUE_FRUIT_RING_SPOT_DEFORM": [r"고리|둥근\s?무늬|동그란\s?무늬|비뚤|일그러|기형|뒤틀"],
    "CLUE_FRUIT_SHRIVEL": [r"쭈그러|쭈글|쪼글|쭈굴|쪼그라|오그라|말라|마르|말랐"],
    "CLUE_FRUIT_SOFT_ROT_ODOR": [r"냄새|악취|고약|구린|썩은\s?내|비었|텅|흐물"],
    "CLUE_FRUIT_STEM_END_ROT": [r"꼭지"],
    "CLUE_GRAY_MOLD": [r"회색|잿빛|쥐색|회백"],
    "CLUE_GREEN_WILT": [r"푸른|파란|파랗|초록|녹색|싱싱한\s?채|생생한\s?채", WILT],
    "CLUE_LEAF_BLISTER_WHITE_SPOT": [r"물집|볼록|부풀|부푼|도톰|솟", WHITE_WORD],
    "CLUE_LEAF_BROWN_FALL": [BROWN, r"떨어|우수수|낙엽"],
    "CLUE_LEAF_DARK_CONCENTRIC_LESION": [r"겹|동심원|나이테|과녁"],
    "CLUE_LEAF_FROG_EYE": [r"개구리|눈동자|눈\s?(같|모양|처럼)|가운데.{0,8}(원|동그라미)"],
    "CLUE_LEAF_IRREGULAR_WHITE_SPOT": [
        WHITE_WORD, r"불규칙|부정형|제각각|들쭉|일정하지|삐뚤|모양이",
    ],
    "CLUE_LEAF_MOSAIC": [r"모자이크|얼룩|알록|색이\s?섞|진하고|연하고"],
    "CLUE_LEAF_SHRINK": [r"쪼그라|쭈그러|오그라|쪼글|쭈글|위축|오글|말려"],
    "CLUE_LEAF_SMALL_BROWN_SPOTS": [BROWN, r"점"],
    "CLUE_LEAF_SPOT_WHITE_CENTER_DARK_EDGE": [WHITE_WORD, r"가장자리|테두리|둘레|바깥"],
    "CLUE_LEAF_UNDERSIDE_SCAB": [r"더뎅이|딱지|볼록|솟|도톰|튀어나|부풀"],
    "CLUE_LEAF_VEIN_CLEARING": [r"잎맥|엽맥|잎줄", r"투명|비쳐|비치|맑|하얗"],
    "CLUE_LEAF_WHITE_DOT_TO_BROWN_RING": [WHITE_WORD, BROWN],
    "CLUE_LEAF_WHITE_POWDER": [POWDER],
    "CLUE_LEAF_WHITE_STAR_SPOTS": [r"별(?!로)"],
    "CLUE_LEAF_YELLOW_DROP_BOTTOM": [YELLOW, r"떨어|낙엽|말라|마르"],
    "CLUE_LESION_BLACK_DOTS_HOLES": [r"구멍|찢어|찢|뚫", BLACK],
    "CLUE_LOWER_LEAF_WILT_SLOW": [r"아래|아랫|밑", WILT],
    "CLUE_NEW_LEAF_NARROW_FERN": [r"고사리|실처럼|가늘|좁"],
    "CLUE_ROOT_BURNT_BLACK": [r"불에|그을|타\s?버|탄\s?(것|듯)|숯|" + BLACK],
    "CLUE_SEEDLING_DAMPING_OFF": [r"모종|어린\s?모|육묘|모판|떡잎|묘목|모들|모가|모의|새싹",
                                  r"쓰러|잘록|넘어|꺾"],
    "CLUE_SHOOT_SHRINK_NECROSIS": [r"새순|순\s?끝|생장점|끝순|어린\s?순"],
    "CLUE_SPOT_YELLOW_HALO": [YELLOW, r"테|둘레|주위|가장자리|둘러"],
    "CLUE_STEM_BASE_DARK_ROT": [DARK],
    "CLUE_STEM_CUT_WHITE_OOZE": [r"잘라|자른|자르|단면|꽂|담그|담갔|물에",
                                 r"우유|우윳|뿌연|뿌옇|하얀\s?물|흰\s?물|액|흘러"],
    "CLUE_STEM_GIRDLE_ROT": [r"둘러|빙|돌아가며|한\s?바퀴|감싸"],
    "CLUE_STEM_INNER_BROWN_ROT": [r"껍질|안쪽|내부"],
    "CLUE_STEM_INSIDE_BROWN": [r"^(?!.*껍질)", r"속|단면"],
    "CLUE_STEM_WHITE_MYCELIUM": [WHITE_WORD, r"곰팡이|균사|솜|실"],
}


def lacks_evidence(text: str, sign_id: str) -> bool:
    """True when the description never says this sign's own feature (EVIDENCE)."""
    groups = EVIDENCE.get(sign_id)
    return groups is not None and not all(re.search(p, text) for p in groups)

# Which part each sign is on, in the words a person would use.
FRUIT = (r"열매|과실|과일|껍질|표면|풋고추|피망|파프리카"
         r"|고추(?!\s*(잎|줄기|밑동|뿌리|포기|모종|그루))")
PARTS: dict[str, str] = {
    "CLUE_FRUIT_SUNKEN_ROUND_SPOT": FRUIT,
    "CLUE_FRUIT_CONCENTRIC_RINGS": FRUIT,
    "CLUE_FRUIT_SPORE_MASS": FRUIT + r"|패인|꺼진",
    "CLUE_STEM_BASE_DARK_ROT": r"줄기|밑동|땅|흙|뿌리|지제부",
    "CLUE_WHOLE_PLANT_WILT": r"포기|그루|전체|통째|식물",
    "CLUE_STEM_INNER_BROWN_ROT": r"줄기|껍질",
    "CLUE_WHITE_SPORE_MASS": r"줄기|밑동|썩|물러|무른",
    **{sign: FRUIT for sign in (
        "CLUE_FRUIT_BLACK_DOTS_WHITE_LESION", "CLUE_FRUIT_BLACK_MOLD_IN_LESION",
        "CLUE_FRUIT_GRAY_ROT_FROM_FLOWER", "CLUE_FRUIT_LESION_DARK_RIM",
        "CLUE_FRUIT_PEPPER_BIRDS_EYE", "CLUE_FRUIT_RING_SPOT_DEFORM", "CLUE_FRUIT_SHRIVEL",
        "CLUE_FRUIT_SOFT_ROT_ODOR", "CLUE_FRUIT_STEM_END_ROT",
    )},
}
LEAF = re.compile(r"잎")
# Other crops, as a word (not inside a longer word). 가지 also means 'branch' ("가지가 꽃잎 붙은
# 데서부터 썩고"), so it counts as eggplant only with a crop word after it.
OTHER_CROP = re.compile(
    r"(?<![가-힣])(고추|토마토|방울토마토|오이|배추|수박|참외|딸기|감자|고구마|호박|양파|마늘|"
    r"파프리카|피망|상추|무|당근|사과|포도|콩|옥수수|벼)(?=$|[^가-힣]|[은는이가을를의에도만])"
    r"|(?<![가-힣])(가지)(?=\s?(밭|모종|농사|재배|열매|잎|포기|그루))"
)
# Names of the same crop (same species, in the official pepper disease texts: 피망 궤양병).
SAME_CROP: dict[str, tuple[str, ...]] = {"고추": ("피망", "파프리카", "풋고추", "청양")}
# Shown with the farm's own crop, so nothing here is tied to one crop (MVP: 고추).
OTHER_CROP_NOTE = (
    "이 밭 작물({crop})이 아닌 작물 이야기 같아요. 지금은 {crop} 단서만 확인할 수 있어요."
)


def other_crop(text: str, crop: str = "고추") -> str | None:
    names = (crop, *SAME_CROP.get(crop, ()))
    if any(name in text for name in names):
        return None
    found = OTHER_CROP.search(text)
    name = found and (found.group(1) or found.group(2))
    return name if name and name not in names else None


# Written when only anthracnose and blight were reviewed (2026-11-26). Since 0006 other diseases
# share the everyday words, so a pattern stays quiet when the text names another disease's sign:
# white mold with black lumps (균핵병) or at the fruit stem end (꼭지썩음병) is not blight's
# white spore mass (evaluation P23·P24, 2026-12-03).
NOT_EVERYDAY: dict[str, str] = {
    "CLUE_WHITE_SPORE_MASS": r"검은\s?(덩어리|알갱이)|균핵|꼭지|곰팡이\s?실",
    # The top part only (균핵병's 지상부) is not the whole plant.
    "CLUE_WHOLE_PLANT_WILT": r"윗부분|위쪽|윗쪽",
    # Dried and drawn in (배꼽썩음, a disorder) is not a sunken spot.
    "CLUE_FRUIT_SUNKEN_ROUND_SPOT": r"말라\s?들어",
    # Fern-like new leaves already include the shrinking (모자이크병's own sign).
    "CLUE_LEAF_SHRINK": r"고사리",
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
