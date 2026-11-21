"""Bounded Korean date extraction for record drafts; no I/O or current-clock access."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from app.weather.summary import KST

DATE_RULE_VERSION = "record-dates-1"
MAX_TEXT_LENGTH = 2000
_WEEKDAYS = "월화수목금토일"
# Boundaries prevent interpreting '내일모레', identifiers or pieces of invalid dates.
_ATOM = (
    r"(?P<relative>오늘|어제|그제|내일)"
    r"|(?P<days>[0-9]+\s*일\s*전)"
    r"|(?P<week>(?:지난|이번)\s*주(?:\s*[월화수목금토일]요일)?)"
    r"|(?P<month>지난\s*달\s*[0-9]+일)"
    r"|(?P<iso>[0-9]{4}-[0-9]{1,2}-[0-9]{1,2})"
    r"|(?P<slash>(?:[0-9]{4}/)?[0-9]{1,2}/[0-9]{1,2})"
    r"|(?P<korean>(?:[0-9]{4}년\s*)?[0-9]{1,2}월\s*[0-9]{1,2}일)"
)
_TOKEN = re.compile(
    r"(?:(?<![\w/.-])|(?<=부터))(?P<atom>" + _ATOM + r")"
    r"(?![./-][0-9])(?=$|[\s,.!?…):;]|부터|까지|(?:에는|에서|에|은|는|도|이|가)(?=$|[\s,.!?…):;]))"
)
# If a date-like qualifier remains, do not silently discard it and select another date.
_UNSUPPORTED = re.compile(
    r"오늘|어제|그제|내일|모레|지난|이번|다음|작년|재작년|올해|내년|장마|이맘때|"
    r"최근|며칠|언젠가|그때|당시|주말|월말|월초|연말|연초|요일|부터|까지|이전|이후|"
    r"[0-9]+\s*(?:년|월|일|주)|[0-9]+[./-][0-9]+|"
    r"(?:한|두|세|네)\s*(?:달|주|해)|쯤|무렵|정도|아마|아니|않|빼고|말고|제외|또는|혹은|마다|"
    r"전후|(?<!\w)경(?=$|\s)|(?<!\w)전(?=$|\s)|(?<!\w)후(?=$|\s)|일경"
)


@dataclass(frozen=True)
class DateInterpretation:
    status: Literal["resolved", "unresolved"]
    start: date | None = None
    end: date | None = None
    question: str | None = None
    reason: str | None = None
    assumed_year: bool = False
    rule_version: str = DATE_RULE_VERSION


def _unresolved(reason: str) -> DateInterpretation:
    return DateInterpretation(
        status="unresolved",
        reason=reason,
        question="기록할 날짜를 연·월·일로 알려 주세요. 기간이면 시작일과 종료일을 알려 주세요.",
    )


def _reference_date(reference: date | datetime) -> date:
    if isinstance(reference, datetime):
        if reference.tzinfo is None or reference.utcoffset() is None:
            raise ValueError("기준 시각에는 시간대가 필요합니다.")
        return reference.astimezone(KST).date()
    if not isinstance(reference, date):
        raise TypeError("기준일은 date 또는 시간대가 있는 datetime이어야 합니다.")
    return reference


def _resolve(match: re.Match, reference: date) -> tuple[date, date, bool]:
    token = re.sub(r"\s+", "", match["atom"])
    assumed_year = False
    if match["relative"]:
        result = reference + timedelta(days={"오늘": 0, "어제": -1, "그제": -2, "내일": 1}[token])
    elif match["days"]:
        result = reference - timedelta(days=int(token[:-2]))
    elif match["week"]:
        monday = reference - timedelta(days=reference.weekday())
        if token.startswith("지난"):
            monday -= timedelta(days=7)
        if token.endswith("요일"):
            result = monday + timedelta(days=_WEEKDAYS.index(token[-3]))
        else:
            return monday, monday + timedelta(days=6), False
    elif match["month"]:
        previous = reference.replace(day=1) - timedelta(days=1)
        result = date(previous.year, previous.month, int(token[3:-1]))
    else:
        numbers = [int(value) for value in re.findall(r"[0-9]+", token)]
        if len(numbers) == 2:
            numbers.insert(0, reference.year)
            assumed_year = True
        result = date(*numbers)
    return result, result, assumed_year


def interpret_record_date(text: str, reference: date | datetime) -> DateInterpretation:
    """Extract one date or inclusive range, otherwise return a clarification.

    A date reference is already an Asia/Seoul calendar date. Aware datetimes
    are converted to KST (UTC+09:00, matching the existing weather contract).
    Yearless dates use the reference year explicitly via assumed_year=True.
    Weeks begin on Monday. Multiple dates require the explicit A부터 B까지 form.
    This bounded parser does not validate the meaning of the rest of a sentence.
    """
    reference_day = _reference_date(reference)
    if not isinstance(text, str):
        raise TypeError("입력 문장은 문자열이어야 합니다.")
    if not text.strip() or len(text) > MAX_TEXT_LENGTH:
        return _unresolved("empty_or_too_long")
    matches = list(_TOKEN.finditer(text))
    if not matches:
        return _unresolved("no_supported_date")
    if len(matches) > 2:
        return _unresolved("multiple_dates")
    is_range = len(matches) == 2
    if is_range:
        first, last = matches
        if text[first.end() : last.start()].strip() != "부터":
            return _unresolved("multiple_dates")
        suffix = re.match(r"\s*까지(?=$|[\s,.!?…):;]|는\s|도\s)", text[last.end() :])
        if suffix is None:
            return _unresolved("incomplete_range")
        residual = text[: first.start()] + " " + text[last.end() + suffix.end() :]
    else:
        only = matches[0]
        residual = text[: only.start()] + " " + text[only.end() :]
    if _UNSUPPORTED.search(residual):
        return _unresolved("ambiguous_or_unsupported")
    try:
        resolved = [_resolve(match, reference_day) for match in matches]
    except (ValueError, OverflowError):
        return _unresolved("invalid_date")
    start, end, assumed = resolved[0]
    if is_range:
        # Do not silently turn overlapping weeks into date endpoints.
        if start != end or resolved[1][0] != resolved[1][1]:
            return _unresolved("range_requires_dates")
        end = resolved[1][1]
        assumed = assumed or resolved[1][2]
        if end < start:
            return _unresolved("reversed_range")
    return DateInterpretation("resolved", start, end, assumed_year=assumed)
