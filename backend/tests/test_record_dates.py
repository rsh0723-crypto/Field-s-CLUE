from datetime import UTC, date, datetime, timedelta

import pytest

from app.record_dates import DATE_RULE_VERSION, interpret_record_date

REFERENCE = date(2026, 11, 20)  # Friday, independent of the machine clock.


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("오늘 물을 줬어요", "2026-11-20"),
        ("어제는 증상을 기록했어요", "2026-11-19"),
        ("그제", "2026-11-18"),
        ("내일 작업 예정", "2026-11-21"),
        ("0일 전", "2026-11-20"),
        ("3일 전 관찰", "2026-11-17"),
        ("  3 일 전  ", "2026-11-17"),
        ("지난주 월요일", "2026-11-09"),
        ("지난 주 일요일에 기록", "2026-11-15"),
        ("이번주 월요일", "2026-11-16"),
        ("이번 주 금요일", "2026-11-20"),
        ("이번 주 일요일", "2026-11-22"),
        ("지난달 3일", "2026-10-03"),
        ("지난 달 31일", "2026-10-31"),
        ("11/3에 물을 줬어요", "2026-11-03"),
        ("11월 3일 관찰", "2026-11-03"),
        ("(11월3일) 관찰", "2026-11-03"),
        ("2025-11-03 관찰", "2025-11-03"),
        ("2025/11/3 관찰", "2025-11-03"),
        ("2025년 11월 3일 관찰", "2025-11-03"),
    ],
)
def test_supported_dates(text, expected):
    result = interpret_record_date(text, REFERENCE)
    assert result.status == "resolved"
    assert result.start == result.end == date.fromisoformat(expected)
    assert result.question is None
    assert result.reason is None
    assert result.rule_version == DATE_RULE_VERSION


@pytest.mark.parametrize(
    ("text", "reference", "expected"),
    [
        ("어제", date(2026, 1, 1), "2025-12-31"),
        ("내일", date(2026, 12, 31), "2027-01-01"),
        ("그제", date(2024, 3, 1), "2024-02-28"),
        ("어제", date(2024, 3, 1), "2024-02-29"),
        ("어제", date(2025, 3, 1), "2025-02-28"),
        ("지난달 31일", date(2026, 1, 1), "2025-12-31"),
        ("지난달 29일", date(2024, 3, 15), "2024-02-29"),
        ("지난주 월요일", date(2026, 1, 1), "2025-12-22"),
        ("이번 주 월요일", date(2026, 1, 1), "2025-12-29"),
        ("이번 주 일요일", date(2026, 1, 1), "2026-01-04"),
        ("이번 주 월요일", date(2026, 11, 22), "2026-11-16"),
    ],
)
def test_calendar_boundaries(text, reference, expected):
    result = interpret_record_date(text, reference)
    assert result.start == result.end == date.fromisoformat(expected)


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("이번 주", "2026-11-16", "2026-11-22"),
        ("지난주 관찰", "2026-11-09", "2026-11-15"),
        ("어제부터 오늘까지 관찰", "2026-11-19", "2026-11-20"),
        ("어제부터오늘까지", "2026-11-19", "2026-11-20"),
        ("11/3부터 11/5까지 물 주기", "2026-11-03", "2026-11-05"),
        ("2025-12-31부터 2026-01-02까지", "2025-12-31", "2026-01-02"),
        ("오늘부터 오늘까지", "2026-11-20", "2026-11-20"),
    ],
)
def test_inclusive_ranges(text, start, end):
    result = interpret_record_date(text, REFERENCE)
    assert result.status == "resolved"
    assert (result.start, result.end) == (date.fromisoformat(start), date.fromisoformat(end))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "  ",
        "물을 줬어요",
        "지난 장마 때",
        "작년 이맘때",
        "내일모레",
        "어제쯤",
        "오늘 아니면 내일",
        "어제가 아니라 오늘",
        "어제 말고",
        "오늘부터",
        "어제까지",
        "어제부터 오늘",
        "오늘부터 어제까지",
        "오늘과 내일",
        "오늘 오늘",
        "어제 오늘 내일",
        "오늘~내일",
        "이번 주부터 지난주까지",
        "12/31부터 1/2까지",
        "지난달 31일",  # October has 31 days: tested separately with a different reference below.
        "2/30",
        "13/1",
        "0/1",
        "11/0",
        "2월 29일",
        "2025-02-29",
        "999999999일 전",
        "999999999999999999999999999999일 전",
        "-3일 전",
        "3.5일 전",
        "3일 후",
        "한 달 전",
        "2025년 11/3",
        "작년 11/3",
        "지난 장마 때 오늘",
        "오늘 13월 2일",
        "2026/11/3/4",
        "11/3.5",
        "2026-11-03.4",
        "2026-11-03-04",
        "12311/3",
        "abc11/3",
        "어제의날씨",
        "오늘 3일 후",
        "오늘 월요일",
        "오늘 이전",
        "어제 전",
        "오늘 이후",
        "오늘마다",
        "아마 오늘",
        "오늘 또는",
        "11/3경",
        "오늘 한 주 전",
        "오늘 경",
        "오늘 전후",
        "오늘 3시간 전",
        "오늘 " + "가" * 2000,
    ],
)
def test_unsupported_does_not_fabricate_dates(text):
    # December makes '지난달 31일' invalid; all other rejection cases remain invalid.
    result = interpret_record_date(text, date(2026, 12, 20))
    assert result.status == "unresolved"
    assert result.start is result.end is None
    assert result.question
    assert result.reason
    assert not result.assumed_year


def test_yearless_dates_declare_reference_year_without_guessing_recent_year():
    result = interpret_record_date("12/31", date(2026, 1, 1))
    assert result.start == date(2026, 12, 31)
    assert result.assumed_year
    assert interpret_record_date("11/3부터 11/5까지", REFERENCE).assumed_year
    assert not interpret_record_date("2025년 11월 3일", REFERENCE).assumed_year


@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        (datetime(2026, 12, 31, 14, 59, tzinfo=UTC), date(2026, 12, 31)),
        (datetime(2026, 12, 31, 15, tzinfo=UTC), date(2027, 1, 1)),
    ],
)
def test_aware_datetime_uses_korean_calendar_day(reference, expected):
    assert interpret_record_date("오늘", reference).start == expected


def test_naive_datetime_and_bad_types_are_not_silently_localized():
    with pytest.raises(ValueError, match="시간대"):
        interpret_record_date("오늘", datetime(2026, 11, 20))
    with pytest.raises(TypeError):
        interpret_record_date("오늘", "2026-11-20")
    with pytest.raises(TypeError):
        interpret_record_date(None, REFERENCE)


@pytest.mark.parametrize(
    ("text", "reference"),
    [
        ("어제", date.min),
        ("내일", date.max),
        ("지난달 1일", date.min),
        ("지난주", date.min),
        ("이번 주", date.max),
    ],
)
def test_date_overflow_returns_clarification(text, reference):
    result = interpret_record_date(text, reference)
    assert result.status == "unresolved"
    assert result.start is result.end is None


def test_relative_dates_remain_deterministic_across_a_leap_year():
    start = date(2024, 1, 1)
    for offset in range(366):
        reference = start + timedelta(days=offset)
        for distance in (0, 1, 2, 7, 31, 366):
            text = f"{distance}일 전"
            result = interpret_record_date(text, reference)
            assert result.start == result.end == reference - timedelta(days=distance)
            assert result == interpret_record_date(text, reference)
