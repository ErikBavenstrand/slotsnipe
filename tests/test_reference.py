from datetime import date

from slotsnipe.models import BookingSession, LicenceInformation, SearchInformation
from slotsnipe.reference import resolve_target
from slotsnipe.settings import Target


class FakeClient:
    """Mimics TrafikverketClient.search_information's progressive disclosure."""

    def search_information(self, session: BookingSession) -> SearchInformation:
        if session.examination_type_id == 0:
            return SearchInformation.model_validate(
                {
                    "examinationTypes": [
                        {"id": 5, "name": "Körprov"},
                        {"id": 6, "name": "Kunskapsprov"},
                    ]
                }
            )
        return SearchInformation.model_validate(
            {
                "locations": [
                    {"id": 1000132, "name": "Farsta"},
                    {"id": 1000140, "name": "Järfälla"},
                ],
                "vehicleTypes": [{"id": 2, "name": "Manuell"}],
                "languages": [{"id": 13, "name": "Svenska"}],
                "tachographTypeId": 1,
                "occasionChoiceId": 1,
                "languageId": 13,
            }
        )


def _identity() -> LicenceInformation:
    return LicenceInformation.model_validate(
        {
            "socialSecurityNumber": "20000101-0000",
            "licenceCategories": [
                {"name": "car", "licences": [{"id": 5, "name": "B", "description": "Personbil"}]}
            ],
        }
    )


def test_resolve_target_maps_names_to_ids() -> None:
    target = Target(
        licence="B",
        exam="Körprov",
        vehicle="Manuell",
        language="Svenska",
        locations=["Farsta", "Järfälla"],
        date_from=date(2026, 7, 20),
        date_to=date(2026, 9, 30),
    )
    resolved = resolve_target(FakeClient(), _identity(), target)  # type: ignore[arg-type]
    assert resolved.licence_id == 5
    assert resolved.examination_type_id == 5
    assert resolved.vehicle_type_id == 2
    assert resolved.language_id == 13
    assert [loc.id for loc in resolved.locations] == [1000132, 1000140]

    queries = resolved.queries()
    assert len(queries) == 2
    _, first = queries[0]
    assert first.location_id == 1000132
    assert first.examination_type_id == 5
    assert first.vehicle_type_id == 2
