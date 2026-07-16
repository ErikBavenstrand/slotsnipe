import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> Mapping[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def licence_information() -> Mapping[str, Any]:
    return load_fixture("licence_information.json")


@pytest.fixture
def search_information() -> Mapping[str, Any]:
    return load_fixture("search_information.json")


@pytest.fixture
def bundles_populated() -> Mapping[str, Any]:
    return load_fixture("occasion_bundles_populated.json")
