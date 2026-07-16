"""Turn raw occasion bundles into de-duplicated, in-range matches."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from slotsnipe.models import NamedRef, Occasion, OccasionBundle
from slotsnipe.reference import ResolvedTarget


@dataclass
class Match:
    """A bookable occasion that matched a target at a location."""

    target: ResolvedTarget
    location: NamedRef
    occasion: Occasion

    @property
    def key(self) -> str:
        """Stable identity used to avoid alerting on the same slot twice."""
        if self.occasion.examination_id not in (None, ""):
            return f"exam:{self.occasion.examination_id}"
        start = self.occasion.start
        stamp = start.isoformat() if start else "?"
        return f"{self.location.id}|{stamp}"

    def describe(self) -> str:
        """Human-readable one-line summary for notifications."""
        start = self.occasion.start
        when = start.strftime("%Y-%m-%d %H:%M") if start else "okänd tid"
        cost = f" · {self.occasion.cost}" if self.occasion.cost else ""
        return f"{self.target.exam} {self.target.licence} — {self.location.name} — {when}{cost}"


def matches_in_range(
    bundles: Sequence[OccasionBundle],
    location: NamedRef,
    target: ResolvedTarget,
    date_from: date,
    date_to: date,
) -> Sequence[Match]:
    """Return matches whose start date is within ``[date_from, date_to]``.

    Undated occasions can't be filtered, so they're surfaced rather than dropped.
    """
    return [
        Match(target, location, occasion)
        for bundle in bundles
        for occasion in bundle.occasions
        if (start := occasion.start) is None or date_from <= start.date() <= date_to
    ]


@dataclass
class SeenStore:
    """Remembers which occasions we've already alerted on, so we notify once."""

    _seen: set[str] = field(default_factory=set[str])

    def take_new(self, matches: Sequence[Match]) -> Sequence[Match]:
        """Return matches not seen before (incl. duplicates within this batch)."""
        fresh: list[Match] = []
        for match in matches:
            if match.key not in self._seen:
                self._seen.add(match.key)
                fresh.append(match)
        return fresh
