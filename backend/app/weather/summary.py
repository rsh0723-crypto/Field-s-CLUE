from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
RAIN_TYPES = frozenset({"1", "2", "4"})


def parse_forecast(forecast: dict, now: datetime):
    """Validate a complete release and return its KST timestamp, grid and forecast points."""
    response = forecast["response"]
    if response["header"]["resultCode"] != "00":
        raise ValueError("성공한 기상청 예보 응답이 아닙니다.")
    raw = response["body"]["items"]["item"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 10000:
        raise ValueError("예보 항목 수를 확인하세요.")
    if int(response["body"]["totalCount"]) != len(raw):
        raise ValueError("예보 페이지가 일부만 있습니다. 전체 응답을 준비하세요.")
    release = None
    grid = None
    points = {}
    wanted = {"TMP", "REH", "POP", "PTY", "PCP"}
    for row in raw:
        current = datetime.strptime(row["baseDate"] + row["baseTime"], "%Y%m%d%H%M")
        current = current.replace(tzinfo=KST)
        coords = (int(row["nx"]), int(row["ny"]))
        if not (1 <= coords[0] <= 149 and 1 <= coords[1] <= 253):
            raise ValueError("예보 격자 범위를 확인하세요.")
        if release is not None and (release != current or grid != coords):
            raise ValueError("여러 발표 시각 또는 격자가 섞여 있습니다.")
        release, grid = current, coords
        if row["category"] not in wanted:
            continue
        when = datetime.strptime(row["fcstDate"] + row["fcstTime"], "%Y%m%d%H%M")
        when = when.replace(tzinfo=KST)
        values = points.setdefault(when, {})
        if row["category"] in values:
            raise ValueError("같은 시각의 예보 항목이 중복됩니다.")
        values[row["category"]] = str(row["fcstValue"]).strip()
    if release is None or release > now or not points:
        raise ValueError("발표 시각 또는 예보 범위를 확인하세요.")
    for when, values in points.items():
        if set(values) != wanted or when <= release:
            raise ValueError("예보의 필수 항목이 없거나 대상 시각이 잘못됐습니다.")
        if not all(values.values()) or values["PTY"] not in {"0", "1", "2", "3", "4"}:
            raise ValueError("강수형태 또는 빈 예보값을 확인하세요.")
        if not (-100 <= float(values["TMP"]) <= 100):
            raise ValueError("기온 범위를 확인하세요.")
        if not (0 <= float(values["REH"]) <= 100 and 0 <= float(values["POP"]) <= 100):
            raise ValueError("습도 또는 강수확률 범위를 확인하세요.")
    return release, grid, points
