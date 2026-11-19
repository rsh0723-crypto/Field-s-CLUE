"""KMA DFS Lambert conformal conic projection for the 5 km forecast grid."""

from math import cos, floor, isfinite, log, pi, radians, remainder, sin, tan

# KMA See-At report, appendix 1 (KMA neighborhood forecast domain).
# https://www.codil.or.kr/filebank/original/RK/OTKCRK181127/OTKCRK181127.pdf
REFERENCE_LATITUDE = 38.0
REFERENCE_LONGITUDE = 126.0
REFERENCE_GRID = (43, 136)
GRID_SIZE = (149, 253)
EARTH_RADIUS_GRID_UNITS = 6371.00877 / 5
STANDARD_LATITUDE_1, STANDARD_LATITUDE_2 = map(radians, (30.0, 60.0))


def _latitude_factor(latitude: float) -> float:
    return tan(pi / 4 + latitude / 2)


_CONE = log(cos(STANDARD_LATITUDE_1) / cos(STANDARD_LATITUDE_2)) / log(
    _latitude_factor(STANDARD_LATITUDE_2) / _latitude_factor(STANDARD_LATITUDE_1)
)
_SCALE = (
    EARTH_RADIUS_GRID_UNITS
    * cos(STANDARD_LATITUDE_1)
    * (_latitude_factor(STANDARD_LATITUDE_1) ** _CONE)
    / _CONE
)
_ORIGIN_RADIUS = _SCALE / _latitude_factor(radians(REFERENCE_LATITUDE)) ** _CONE


def kma_grid(latitude: float, longitude: float) -> tuple[int, int]:
    if not (
        isfinite(latitude)
        and isfinite(longitude)
        and -90 < latitude < 90
        and -180 <= longitude <= 180
    ):
        raise ValueError("위치 입력 범위를 확인하세요.")
    latitude_factor = _latitude_factor(radians(latitude))
    if latitude_factor <= 0:
        raise ValueError("위치 입력 범위를 확인하세요.")
    radius = _SCALE / latitude_factor**_CONE
    angle = _CONE * radians(remainder(longitude - REFERENCE_LONGITUDE, 360))
    nx = floor(REFERENCE_GRID[0] + radius * sin(angle) + 0.5)
    ny = floor(REFERENCE_GRID[1] + _ORIGIN_RADIUS - radius * cos(angle) + 0.5)
    if not (1 <= nx <= GRID_SIZE[0] and 1 <= ny <= GRID_SIZE[1]):
        raise ValueError("기상청 단기예보 격자 범위를 벗어났습니다.")
    return nx, ny
