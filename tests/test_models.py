from collections.abc import Mapping
from datetime import datetime
from typing import Any

from slotsnipe.models import (
    ActiveReservation,
    ActiveReservations,
    BookingSession,
    LicenceInformation,
    Occasion,
    OccasionBundle,
    OccasionBundleQuery,
)


def test_licence_parses_from_real_fixture(licence_information: Mapping[str, Any]) -> None:
    info = LicenceInformation.model_validate(licence_information["data"])
    by_name = {lic.name: lic.id for lic in info.all_licences()}
    assert by_name["B"] == 5
    assert by_name["A"] == 4
    assert by_name["A1"] == 2


def test_booking_session_serializes_camelcase() -> None:
    dumped = BookingSession(social_security_number="20000101-0000", licence_id=5).model_dump(
        by_alias=True
    )
    assert dumped["socialSecurityNumber"] == "20000101-0000"
    assert dumped["licenceId"] == 5
    assert dumped["examinationTypeId"] == 0


def test_query_omits_none_and_uses_camelcase() -> None:
    query = OccasionBundleQuery(location_id=1000132, examination_type_id=5, vehicle_type_id=2)
    dumped = query.model_dump(by_alias=True, exclude_none=True)
    assert dumped["locationId"] == 1000132
    assert dumped["vehicleTypeId"] == 2
    assert "languageId" not in dumped


def test_occasion_start_and_cost(bundles_populated: Mapping[str, Any]) -> None:
    bundle = OccasionBundle.model_validate(bundles_populated["data"]["bundles"][0])
    occasion = bundle.occasions[0]
    assert occasion.start == datetime.fromisoformat("2026-08-05T09:00:00")
    assert occasion.cost == "1 000 kr"


def test_occasion_start_falls_back_to_extra_date() -> None:
    occasion = Occasion.model_validate({"date": "2026-09-09T08:30:00"})
    assert occasion.start == datetime.fromisoformat("2026-09-09T08:30:00")


def test_active_reservations_null_is_empty() -> None:
    parsed = ActiveReservations.model_validate(
        {"activeReservations": None, "addPrepaidPhotoFeePossible": False}
    )
    assert parsed.active_reservations is None


def test_active_reservation_describe() -> None:
    reservation = ActiveReservation.model_validate(
        {
            "examinationId": 40576275,
            "examinationName": "Körprov 96",
            "startDate": "2026-07-17 09:15",
            "reservationExpires": "2026-07-16 00:22:19",
        }
    )
    assert reservation.examination_id == 40576275
    assert "Körprov 96" in reservation.describe()
    assert "hold until" in reservation.describe()
