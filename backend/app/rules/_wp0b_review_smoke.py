"""Synthetic input for the temporary Claude review verification PR."""


def ordered_fixture_labels(labels: tuple[str, ...]) -> tuple[str, ...]:
    """Return distinct synthetic labels in first-seen order."""
    return tuple(dict.fromkeys(labels))
