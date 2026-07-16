"""Resolve human-friendly config names into the numeric ids the API needs.

The wizard is progressive: ``search-information`` for a licence returns its exam
types; re-querying with a chosen exam type returns that exam's locations /
vehicles / languages. We follow the same two-step dance.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import httpx

from slotsnipe.client import TrafikverketClient
from slotsnipe.models import (
    BookingSession,
    Licence,
    LicenceInformation,
    NamedRef,
    OccasionBundleQuery,
    SearchInformation,
)
from slotsnipe.settings import Target


class ResolutionError(RuntimeError):
    """Raised when a configured name can't be matched to an API id."""


@dataclass
class ResolvedTarget:
    """A target with every human name resolved to a numeric id, ready to query."""

    licence: str
    exam: str
    ssn: str
    licence_id: int
    examination_type_id: int
    date_from: date
    date_to: date
    locations: Sequence[NamedRef]
    vehicle_type_id: int | None = None
    language_id: int | None = None
    tachograph_type_id: int | None = None
    occasion_choice_id: int | None = None

    def booking_session(self) -> BookingSession:
        """Build the ``bookingSession`` for this target."""
        return BookingSession(
            social_security_number=self.ssn,
            licence_id=self.licence_id,
            examination_type_id=self.examination_type_id,
        )

    def queries(self) -> Sequence[tuple[NamedRef, OccasionBundleQuery]]:
        """Build one availability query per configured location."""
        return [
            (
                location,
                OccasionBundleQuery(
                    location_id=location.id,
                    examination_type_id=self.examination_type_id,
                    vehicle_type_id=self.vehicle_type_id,
                    language_id=self.language_id,
                    tachograph_type_id=self.tachograph_type_id,
                    occasion_choice_id=self.occasion_choice_id,
                ),
            )
            for location in self.locations
        ]


def _find(items: Sequence[NamedRef], name: str, label: str) -> NamedRef:
    wanted = name.strip().casefold()
    for item in items:
        if (item.name or "").strip().casefold() == wanted:
            return item
    for item in items:
        if wanted in (item.name or "").strip().casefold():
            return item
    available = ", ".join(repr(item.name) for item in items) or "(none — check eligibility)"
    msg = f"{label} {name!r} not found. Available: {available}"
    raise ResolutionError(msg)


def _resolve_exam(
    client: TrafikverketClient,
    licence_info: LicenceInformation,
    licence: str,
    exam: str,
) -> tuple[NamedRef, NamedRef, SearchInformation]:
    """Resolve licence + exam, returning both refs and that exam's search-information."""
    lic = _find(licence_info.all_licences(), licence, "licence")
    base = BookingSession(
        social_security_number=licence_info.social_security_number, licence_id=lic.id
    )
    exam_ref = _find(client.search_information(base).examination_types, exam, "exam type")
    with_exam = BookingSession(
        social_security_number=licence_info.social_security_number,
        licence_id=lic.id,
        examination_type_id=exam_ref.id,
    )
    return lic, exam_ref, client.search_information(with_exam)


def available_options(
    client: TrafikverketClient,
    licence_info: LicenceInformation,
    licence: str,
    exam: str,
) -> SearchInformation:
    """Return reference data (locations, vehicle types, languages) for a licence + exam.

    Backs `slotsnipe options`, which lets users discover the exact names to put in
    ``config.yaml``.
    """
    _, _, info = _resolve_exam(client, licence_info, licence, exam)
    return info


def eligible_licences(
    client: TrafikverketClient, licence_info: LicenceInformation
) -> Sequence[tuple[Licence, Sequence[NamedRef]]]:
    """Licences the user can currently book, each with its available exam types.

    Probes ``search-information`` per licence; the API 5xxs on ineligible ones, which
    we skip. Backs `slotsnipe eligible`.
    """
    out: list[tuple[Licence, Sequence[NamedRef]]] = []
    for licence in licence_info.all_licences():
        session = BookingSession(
            social_security_number=licence_info.social_security_number, licence_id=licence.id
        )
        try:
            info = client.search_information(session)
        except httpx.HTTPError:
            continue
        if info.can_book_licence or info.examination_types:
            out.append((licence, info.examination_types))
    return out


def resolve_target(
    client: TrafikverketClient, licence_info: LicenceInformation, target: Target
) -> ResolvedTarget:
    """Resolve a configured :class:`Target` into a queryable :class:`ResolvedTarget`."""
    lic, exam, info = _resolve_exam(client, licence_info, target.licence, target.exam)

    locations = [_find(info.locations, name, "location") for name in target.locations]

    vehicle_id = info.vehicle_type_id
    if target.vehicle and info.vehicle_types:
        vehicle_id = _find(info.vehicle_types, target.vehicle, "vehicle type").id

    language_id = info.language_id
    if target.language and info.languages:
        language_id = _find(info.languages, target.language, "language").id

    return ResolvedTarget(
        licence=target.licence,
        exam=target.exam,
        ssn=licence_info.social_security_number,
        licence_id=lic.id,
        examination_type_id=exam.id,
        date_from=target.date_from,
        date_to=target.date_to,
        locations=locations,
        vehicle_type_id=vehicle_id,
        language_id=language_id,
        tachograph_type_id=info.tachograph_type_id,
        occasion_choice_id=info.occasion_choice_id,
    )
