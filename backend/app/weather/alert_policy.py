from dataclasses import dataclass
from datetime import datetime, time, timedelta

from app.weather.summary import KST

RULE_VERSION = "forecast-alerts-1"


@dataclass(frozen=True)
class AlertPolicy:
    # A4/A5 provisional settings, used for delivery and grouping only.
    rain_gap: timedelta = timedelta(hours=6)
    quiet_start: time = time(21)
    quiet_end: time = time(6)

    def __post_init__(self):
        if self.rain_gap <= timedelta(0) or self.quiet_start <= self.quiet_end:
            raise ValueError("Expected a positive rain gap and overnight quiet hours.")

    def available_at(self, now: datetime) -> datetime:
        local = now.astimezone(KST)
        if self.quiet_end <= local.time() < self.quiet_start:
            return now
        day = local.date() + timedelta(days=int(local.time() >= self.quiet_start))
        return datetime.combine(day, self.quiet_end, KST)


DEFAULT_POLICY = AlertPolicy()


def rain_groups(times: list[datetime], gap: timedelta) -> list[list[datetime]]:
    groups: list[list[datetime]] = []
    for moment in sorted(set(times)):
        if not groups or moment - groups[-1][-1] > gap:
            groups.append([])
        groups[-1].append(moment)
    return groups
