"""Typed models for the Trafikverket booking API (``/Boka``).

Field names mirror the live API (camelCase JSON, snake_case Python via the alias
generator). Response models use ``extra="allow"`` because payloads carry more
fields than we model; the accessors tolerate the known naming variants.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import cast

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel


class _Camel(BaseModel):
    """Base model mapping snake_case attributes to the API's camelCase JSON."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="allow",
    )


# --- reference data -------------------------------------------------------


class NamedRef(_Camel):
    """A generic ``{id, name}`` reference (exam type, location, vehicle, language)."""

    id: int
    name: str | None = None


class Licence(NamedRef):
    """A licence category the user can book (e.g. B / Personbil)."""

    description: str | None = None
    category: str | None = None


class LicenceCategory(_Camel):
    """A group of related licences returned by ``licence-information``."""

    name: str | None = None
    licences: list[Licence] = Field(default_factory=list[Licence])


class LicenceInformation(_Camel):
    """Response of ``licence-information``: the user's SSN and bookable licences."""

    social_security_number: str
    licence_categories: list[LicenceCategory] = Field(default_factory=list[LicenceCategory])

    def all_licences(self) -> Sequence[Licence]:
        """Flatten every category's licences into a single list."""
        return [lic for cat in self.licence_categories for lic in cat.licences]


class SearchInformation(_Camel):
    """Response of ``search-information``: the options available for a search."""

    can_book_licence: bool = False
    examination_types: list[NamedRef] = Field(default_factory=list[NamedRef])
    locations: list[NamedRef] = Field(default_factory=list[NamedRef])
    vehicle_types: list[NamedRef] = Field(default_factory=list[NamedRef])
    languages: list[NamedRef] = Field(default_factory=list[NamedRef])
    tachograph_type_id: int | None = None
    occasion_choice_id: int | None = None
    language_id: int | None = None
    vehicle_type_id: int | None = None

    @field_validator("locations", mode="before")
    @classmethod
    def _flatten_locations(cls, value: object) -> object:
        """Real locations are nested as ``{"location": {id, name, …}}`` — unwrap them."""
        if not isinstance(value, list):
            return value
        flattened: list[object] = []
        for entry in cast("list[object]", value):
            location: object = entry
            if isinstance(entry, dict):
                inner = cast("dict[str, object]", entry).get("location")
                if isinstance(inner, dict):
                    location = cast("dict[str, object]", inner)
            flattened.append(location)
        return flattened


# --- request payloads -----------------------------------------------------


class BookingSession(_Camel):
    """The ``bookingSession`` object sent with most requests."""

    social_security_number: str
    licence_id: int
    booking_mode_id: int = 0
    ignore_debt: bool = False
    ignore_booking_hindrance: bool = False
    examination_type_id: int = 0
    exclude_examination_categories: list[int] = Field(default_factory=list[int])
    reschedule_type_id: int = 0
    payment_is_active: bool = False
    payment_reference: str = ""
    payment_url: str = ""
    searched_months: int = 0


class OccasionBundleQuery(_Camel):
    """The ``occasionBundleQuery`` describing which times to search for."""

    location_id: int
    examination_type_id: int
    start_date: str = "1970-01-01T00:00:00.000Z"
    searched_months: int = 0
    nearby_location_ids: list[int] = Field(default_factory=list[int])
    language_id: int | None = None
    vehicle_type_id: int | None = None
    tachograph_type_id: int | None = None
    occasion_choice_id: int | None = None


# --- availability response ------------------------------------------------


class Duration(_Camel):
    """Start/end timestamps of a bookable occasion."""

    start: datetime | None = None
    end: datetime | None = None


class Occasion(_Camel):
    """A single bookable time. Schema is tolerant across API versions."""

    examination_id: str | int | None = None
    duration: Duration | None = None
    location_id: int | None = None
    location_name: str | None = None
    examination_type_id: int | None = None
    vehicle_type_id: int | None = None
    cost: str | None = None  # a display string from the API, e.g. "1 000 kr"

    def _extra(self, *keys: str) -> object | None:
        extra = self.model_extra or {}
        for key in keys:
            if extra.get(key) not in (None, ""):
                return extra[key]
        return None

    @property
    def start(self) -> datetime | None:
        """Best-effort start timestamp, tolerating ``duration``/``date`` variants."""
        if self.duration and self.duration.start:
            return self.duration.start
        raw = self._extra("date", "startDate", "start")
        if isinstance(raw, str):
            try:
                return datetime.fromisoformat(raw)
            except ValueError:
                return None
        return None


class OccasionBundle(_Camel):
    """A bundle of one or more occasions (usually one, for a körprov)."""

    occasions: list[Occasion] = Field(default_factory=list[Occasion])


class OccasionBundlesResult(_Camel):
    """Response body of ``occasion-bundles``."""

    bundles: list[OccasionBundle] = Field(default_factory=list[OccasionBundle])
    searched_months: int = 0


class ApiEnvelope(_Camel):
    """The ``{data, status, url}`` wrapper every endpoint returns."""

    data: object = None
    status: int | None = None
    url: str | None = None


class ActiveReservation(_Camel):
    """A currently-held reservation (a 15-min hold or a confirmed booking)."""

    examination_id: int | str | None = None
    examination_name: str | None = None
    location_id: int | None = None
    start_date: str | None = None
    reservation_expires: str | None = None

    def describe(self) -> str:
        """Human-readable one-line summary."""
        parts = [str(p) for p in (self.examination_name, self.start_date) if p]
        summary = " — ".join(parts) if parts else f"reservation {self.examination_id}"
        if self.reservation_expires:
            summary += f" (hold until {self.reservation_expires})"
        return summary


class ActiveReservations(_Camel):
    """Response of ``get-active-reservations``."""

    active_reservations: list[ActiveReservation] | None = None
