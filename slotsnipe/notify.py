"""Notifications: ntfy phone push, plus a fan-out dispatcher.

The :class:`Notifier` protocol and :func:`dispatch` keep the monitor decoupled from
the channel (and let ``check`` run with no notifiers at all); ntfy is currently the
only implementation.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx

from slotsnipe.settings import NtfySettings

log = logging.getLogger(__name__)

_NTFY_TIMEOUT = 15.0
# A misbehaving notifier must never crash the monitor; these are the transport
# failures expected from the ntfy (httpx) channel.
_NOTIFY_ERRORS = (httpx.HTTPError, OSError)


@dataclass
class Notification:
    """A message to deliver as a notification."""

    title: str
    message: str
    url: str = "https://fp.trafikverket.se/Boka/ng/"
    priority: int = 5


class Notifier(Protocol):
    """Something that can deliver a :class:`Notification`."""

    name: str

    def send(self, note: Notification) -> None:
        """Deliver the notification, raising on transport failure."""


class NtfyNotifier:
    """Delivers notifications as ntfy pushes via the JSON publishing endpoint."""

    name = "ntfy"

    def __init__(self, cfg: NtfySettings) -> None:
        self._cfg = cfg

    def send(self, note: Notification) -> None:
        """Publish the notification to the configured ntfy topic."""
        body = {
            "topic": self._cfg.topic,
            "title": note.title,
            "message": note.message,
            "priority": note.priority or self._cfg.priority,
            "tags": ["checkered_flag", "car"],
            "click": note.url,
        }
        headers = {"Authorization": f"Bearer {self._cfg.token}"} if self._cfg.token else {}
        resp = httpx.post(
            self._cfg.server.rstrip("/"), json=body, headers=headers, timeout=_NTFY_TIMEOUT
        )
        resp.raise_for_status()


def build_notifiers(cfg: NtfySettings) -> Sequence[Notifier]:
    """Instantiate the configured notifiers."""
    return [NtfyNotifier(cfg)]


def dispatch(notifiers: Sequence[Notifier], note: Notification) -> None:
    """Send to every channel; a failing channel never blocks the others."""
    for notifier in notifiers:
        try:
            notifier.send(note)
        except _NOTIFY_ERRORS:
            log.exception("notifier %s failed", notifier.name)
        else:
            log.info("notified via %s: %s", notifier.name, note.title)
