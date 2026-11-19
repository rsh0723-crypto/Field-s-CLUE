"""Temporary synthetic input for the WP0b review check."""


def ordered_fixture_labels(labels: tuple[str, ...]) -> tuple[str, ...]:
    """Return distinct fixture labels in first-seen order."""
    return tuple(dict.fromkeys(labels))
