"""Reusable BankID authentication-order flow.

Shared by ``slotsnipe login`` (terminal QR scanned with a phone) and the
monitor's automatic re-auth (which relays a tappable BankID link to the phone).
The QR is for scanning from another screen; :attr:`BankIdOrder.app_link` opens the
BankID app on the phone directly (same-device).
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import httpx

from slotsnipe.client import BASE_URL, HEADERS

_TIMEOUT = 30.0
_APP_LINK = "https://app.bankid.com/?autostarttoken={token}&redirect=null"


class BankIdStatus(StrEnum):
    """BankID ``collectionStatus`` values returned while polling."""

    PENDING = "Pending"
    SIGN = "Sign"
    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"
    ERROR = "Error"
    EXPIRED = "Expired"


_TERMINAL_STATES = frozenset(
    {BankIdStatus.FAILED, BankIdStatus.CANCELLED, BankIdStatus.ERROR, BankIdStatus.EXPIRED}
)


@dataclass
class BankIdOrder:
    """A started BankID order: how to poll it and how to launch it."""

    reference: Mapping[str, str]
    autostart_token: str
    qr_code: str

    @property
    def app_link(self) -> str:
        """Deeplink that opens the BankID app for same-device authentication."""
        return _APP_LINK.format(token=self.autostart_token)


@dataclass
class BankIdPoll:
    """Result of one status poll."""

    status: str | None
    qr_code: str | None

    @property
    def completed(self) -> bool:
        """Whether authentication finished successfully."""
        return self.status == BankIdStatus.COMPLETED

    @property
    def failed(self) -> bool:
        """Whether the order reached a terminal failure/expiry state."""
        return self.status in _TERMINAL_STATES


def new_client() -> httpx.Client:
    """Create an HTTP client for an authentication order (accumulates cookies)."""
    return httpx.Client(base_url=BASE_URL, headers=HEADERS, timeout=_TIMEOUT)


def begin(client: httpx.Client) -> BankIdOrder:
    """Start a BankID order and return its QR + autostart token."""
    resp = client.post("/begin-authentication", json={})
    resp.raise_for_status()
    data: Mapping[str, Any] = resp.json()["data"]
    reference = {
        "referenceId": data["referenceId"],
        "qrStartToken": data["qrStartToken"],
        "qrStartSecret": data["qrStartSecret"],
        "qrStartTime": data["qrStartTime"],
    }
    return BankIdOrder(
        reference=reference,
        autostart_token=data["autostartToken"],
        qr_code=data["qrCode"],
    )


def poll(client: httpx.Client, order: BankIdOrder) -> BankIdPoll:
    """Poll the order once for its current status and refreshed QR."""
    resp = client.post("/check-authentication-status-qr", json=dict(order.reference))
    resp.raise_for_status()
    data: Mapping[str, Any] = resp.json().get("data") or {}
    return BankIdPoll(status=data.get("collectionStatus"), qr_code=data.get("qrCode"))


def save(client: httpx.Client, session_file: Path) -> None:
    """Persist the client's cookies to a session file (storage_state-style JSON)."""
    client.post("/is-authorizied", json={})  # let the auth cookie settle
    cookies = [
        {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
        for c in client.cookies.jar
    ]
    session_file.parent.mkdir(parents=True, exist_ok=True)
    session_file.write_text(
        json.dumps({"cookies": cookies, "origins": []}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
