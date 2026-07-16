"""Load the Trafikverket cookies from the saved BankID session file.

The file is written by ``slotsnipe login`` (a ``storage_state``-style cookies JSON).
Expiry isn't checked here — the authoritative signal is a live ``HTTP 400``/redirect
on an authenticated call, which the client raises as :class:`SessionExpiredError`.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

DOMAIN_MATCH = "trafikverket.se"


class SessionExpiredError(RuntimeError):
    """Raised when the cached BankID session is missing or no longer accepted."""


class _StoredCookie(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    value: str
    domain: str = ""


class _StorageState(BaseModel):
    model_config = ConfigDict(extra="allow")

    cookies: list[_StoredCookie] = Field(default_factory=list[_StoredCookie])


class Session:
    """The Trafikverket cookies from a saved session, ready for the HTTP client."""

    def __init__(self, cookies: Mapping[str, str]) -> None:
        self.cookies = cookies

    @classmethod
    def load(cls, path: Path) -> Self:
        """Load the Trafikverket cookies from a session JSON file."""
        if not path.exists():
            msg = f"No session file at {path}. Run `slotsnipe login` first."
            raise SessionExpiredError(msg)
        state = _StorageState.model_validate_json(path.read_text(encoding="utf-8"))
        cookies = {c.name: c.value for c in state.cookies if DOMAIN_MATCH in c.domain}
        if not cookies:
            msg = f"Session file {path} has no Trafikverket cookies."
            raise SessionExpiredError(msg)
        return cls(cookies)
