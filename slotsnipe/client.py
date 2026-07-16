"""HTTP client for the Trafikverket booking API.

All endpoint knowledge lives here. The header set below is load-bearing: without
``x-requested-with``/``referer``/``origin`` the WAF silently tarpits the request
(observed ``ETIMEDOUT``), and without the session cookies it returns ``HTTP 400``.
Both were verified against the live API on 2026-07-15.
"""

from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Self

import httpx

from slotsnipe.models import (
    ActiveReservation,
    ActiveReservations,
    ApiEnvelope,
    BookingSession,
    LicenceInformation,
    Occasion,
    OccasionBundle,
    OccasionBundleQuery,
    OccasionBundlesResult,
    SearchInformation,
)
from slotsnipe.session import Session, SessionExpiredError

BASE_URL = "https://fp.trafikverket.se/Boka"
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36"
)
HEADERS = {
    "Content-Type": "application/json; charset=UTF-8",
    "Accept": "application/json, text/plain, */*",
    "X-Requested-With": "XMLHttpRequest",
    "Origin": "https://fp.trafikverket.se",
    "Referer": "https://fp.trafikverket.se/Boka/ng/",
    "User-Agent": _USER_AGENT,
    "Accept-Language": "sv-SE",
}
_SESSION_DEAD_STATUSES = frozenset(
    {
        HTTPStatus.MOVED_PERMANENTLY,
        HTTPStatus.FOUND,
        HTTPStatus.SEE_OTHER,
        HTTPStatus.TEMPORARY_REDIRECT,
        HTTPStatus.PERMANENT_REDIRECT,
        HTTPStatus.BAD_REQUEST,
        HTTPStatus.UNAUTHORIZED,
        HTTPStatus.FORBIDDEN,
    }
)


class TrafikverketClient:
    """Thin, typed wrapper over the booking endpoints, authenticated by cookies."""

    def __init__(self, session: Session, *, timeout: float = 30.0) -> None:
        self._http = httpx.Client(
            base_url=BASE_URL,
            headers=HEADERS,
            cookies=dict(session.cookies),
            timeout=timeout,
            follow_redirects=False,
        )

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _post(self, path: str, body: Mapping[str, object]) -> object:
        try:
            resp = self._http.post(f"/{path}", json=body)
        except httpx.TimeoutException as exc:
            msg = f"Request to {path} timed out (WAF tarpit or network): {exc}"
            raise SessionExpiredError(msg) from exc
        if resp.status_code in _SESSION_DEAD_STATUSES:
            msg = (
                f"{path} returned HTTP {resp.status_code} — BankID session expired. "
                "Run `slotsnipe login` again."
            )
            raise SessionExpiredError(msg)
        resp.raise_for_status()
        return ApiEnvelope.model_validate(resp.json()).data

    def licence_information(self) -> LicenceInformation:
        """Fetch the logged-in user's SSN and bookable licences (empty-body POST)."""
        return LicenceInformation.model_validate(self._post("licence-information", {}))

    def search_information(self, session: BookingSession) -> SearchInformation:
        """Fetch reference data (exam types, locations, vehicles) for a selection."""
        payload = {"bookingSession": session.model_dump(by_alias=True, mode="json")}
        return SearchInformation.model_validate(self._post("search-information", payload))

    def occasion_bundles(
        self, session: BookingSession, query: OccasionBundleQuery
    ) -> Sequence[OccasionBundle]:
        """Search for available times matching the query."""
        payload = {
            "bookingSession": session.model_dump(by_alias=True, mode="json"),
            "occasionBundleQuery": query.model_dump(by_alias=True, exclude_none=True, mode="json"),
        }
        result = OccasionBundlesResult.model_validate(self._post("occasion-bundles", payload))
        return result.bundles

    def create_reservation(self, session: BookingSession, occasion: Occasion) -> None:
        """Place the ~15-minute hold on a specific occasion.

        The API confirms the hold with envelope ``data: null`` (the reservation is
        tracked server-side; see ``active_reservations``).
        """
        payload = {
            "bookingSession": session.model_dump(by_alias=True, mode="json"),
            "occasionBundle": {"occasions": [occasion.model_dump(by_alias=True, mode="json")]},
        }
        self._post("create-reservation", payload)

    def active_reservations(self) -> Sequence[ActiveReservation]:
        """List the user's currently-held reservations (holds + bookings)."""
        data = self._post("get-active-reservations", {})
        if data is None:  # the API returns null when there's nothing
            return []
        return ActiveReservations.model_validate(data).active_reservations or []

    def cancel_reservation(self, examination_id: int | str) -> None:
        """Cancel a single reservation by its examination id."""
        self._post("delete-active-reservation", {"examinationId": examination_id})

    def cancel_all_reservations(self, examination_ids: Sequence[int | str]) -> None:
        """Cancel every listed reservation in one call."""
        self._post("delete-all-active-reservations", {"examinationIds": list(examination_ids)})
