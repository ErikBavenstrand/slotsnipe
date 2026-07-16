from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from slotsnipe.matcher import Match, SeenStore, matches_in_range
from slotsnipe.models import NamedRef, Occasion, OccasionBundle
from slotsnipe.reference import ResolvedTarget


def _target() -> ResolvedTarget:
    return ResolvedTarget(
        licence="B",
        exam="Körprov",
        ssn="20000101-0000",
        licence_id=5,
        examination_type_id=5,
        date_from=date(2026, 7, 20),
        date_to=date(2026, 9, 30),
        locations=[NamedRef(id=1000132, name="Farsta")],
    )


def _bundles(fixture: Mapping[str, Any]) -> Sequence[OccasionBundle]:
    return [OccasionBundle.model_validate(b) for b in fixture["data"]["bundles"]]


def test_date_range_filters_out_of_range(bundles_populated: Mapping[str, Any]) -> None:
    target = _target()
    location = target.locations[0]
    found = matches_in_range(
        _bundles(bundles_populated), location, target, target.date_from, target.date_to
    )
    assert len(found) == 1
    assert found[0].occasion.examination_id == "occ-in-range"
    assert "Farsta" in found[0].describe()


def test_seen_store_dedupes(bundles_populated: Mapping[str, Any]) -> None:
    target = _target()
    location = target.locations[0]
    matches = matches_in_range(
        _bundles(bundles_populated), location, target, date(2026, 1, 1), date(2027, 1, 1)
    )
    store = SeenStore()
    assert len(store.take_new(matches)) == 2
    assert list(store.take_new(matches)) == []


def test_match_key_prefers_examination_id() -> None:
    target = _target()
    match = Match(target, target.locations[0], Occasion.model_validate({"examinationId": "x1"}))
    assert match.key == "exam:x1"
