"""The polling loop: resolve targets, poll occasion-bundles, act + notify.

On session expiry the monitor does not die: it relays a tappable BankID link to
your phone (and tells you to run ``login`` as a fallback), watches for a fresh
session from either path, then resumes automatically.
"""

import logging
import random
import time
from collections.abc import Sequence
from typing import Self

import httpx

from slotsnipe import bankid
from slotsnipe.bankid import BankIdOrder
from slotsnipe.client import TrafikverketClient
from slotsnipe.matcher import Match, SeenStore, matches_in_range
from slotsnipe.models import LicenceInformation
from slotsnipe.notify import Notification, Notifier, dispatch
from slotsnipe.reference import ResolvedTarget, resolve_target
from slotsnipe.session import Session, SessionExpiredError
from slotsnipe.settings import Mode, Settings

log = logging.getLogger(__name__)

_JITTER = 0.2
_REAUTH_POLL_SECONDS = 3.0
_REISSUE_SECONDS = 150.0  # start a fresh BankID order + push before the old expires
_MAX_SLOTS_IN_PUSH = 10  # cap slots listed in one notify-mode push


def _start_ts(match: Match) -> float:
    """Sort key: earliest start first, undated slots last."""
    start = match.occasion.start
    return start.timestamp() if start else float("inf")


class Monitor:
    """Resolves targets once, polls for matching slots, and self-heals on expiry."""

    def __init__(self, settings: Settings, notifiers: Sequence[Notifier]) -> None:
        self.settings = settings
        self.notifiers = notifiers
        self.seen = SeenStore()
        self.resolved: Sequence[ResolvedTarget] = []
        self._client: TrafikverketClient | None = None
        self._identity: LicenceInformation | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP client, if any."""
        if self._client is not None:
            self._client.close()

    @property
    def client(self) -> TrafikverketClient:
        """The active API client (call :meth:`start` first)."""
        if self._client is None:
            msg = "monitor not started"
            raise RuntimeError(msg)
        return self._client

    @property
    def identity(self) -> LicenceInformation:
        """The logged-in user's licence information (call :meth:`start` first)."""
        if self._identity is None:
            msg = "monitor not started"
            raise RuntimeError(msg)
        return self._identity

    def _connect(self) -> tuple[TrafikverketClient, LicenceInformation]:
        """Build a client from the session file and fetch identity (raises if invalid)."""
        client = TrafikverketClient(Session.load(self.settings.session_file))
        return client, client.licence_information()

    def start(self) -> None:
        """Load the session and identity; raises SessionExpiredError if unusable."""
        self._client, self._identity = self._connect()

    def resolve(self) -> None:
        """Resolve every configured target's human names into ids (once)."""
        self.resolved = [
            resolve_target(self.client, self.identity, target) for target in self.settings.targets
        ]
        for rt in self.resolved:
            locations = ", ".join(loc.name or str(loc.id) for loc in rt.locations)
            log.info(
                "target: %s/%s (examId=%s) @ [%s] %s..%s",
                rt.licence,
                rt.exam,
                rt.examination_type_id,
                locations,
                rt.date_from,
                rt.date_to,
            )

    def poll_once(self) -> Sequence[Match]:
        """Query availability for every target/location and return all matches."""
        found: list[Match] = []
        for rt in self.resolved:
            session = rt.booking_session()
            for location, query in rt.queries():
                bundles = self.client.occasion_bundles(session, query)
                found.extend(matches_in_range(bundles, location, rt, rt.date_from, rt.date_to))
        return found

    def handle(self, fresh: Sequence[Match]) -> bool:
        """Notify about / act on fresh matches. Returns True if the monitor should stop."""
        ordered = sorted(fresh, key=_start_ts)
        if self.settings.mode == Mode.NOTIFY:
            self._notify_slots(ordered)
            return False
        # reserve mode: place a ~15-min hold on the single earliest slot, then stop.
        match = ordered[0]
        self.client.create_reservation(match.target.booking_session(), match.occasion)
        log.info("reserved %s", match.describe())
        dispatch(
            self.notifiers,
            Notification(
                title="⏳ Provtid reserverad!",
                message=f"{match.describe()}\nReserved — open the Trafikverket app to finish.",
                priority=5,
            ),
        )
        return True

    def _notify_slots(self, ordered: Sequence[Match]) -> None:
        shown = [m.describe() for m in ordered[:_MAX_SLOTS_IN_PUSH]]
        extra = len(ordered) - len(shown)
        message = "\n".join(shown)
        if extra > 0:
            message += f"\n…and {extra} more"
        dispatch(
            self.notifiers,
            Notification(
                title=f"🚗 {len(ordered)} ledig(a) provtid(er)!",
                message=message,
                priority=4,
            ),
        )

    def run_forever(self) -> None:
        """Poll until interrupted, re-authenticating in place whenever expiry hits.

        Startup is part of the resilient loop: an already-expired session at launch
        triggers the same re-auth flow (push a BankID link, wait) instead of exiting.
        """
        log.info(
            "monitoring every ~%ss (mode=%s)",
            self.settings.poll_interval_seconds,
            self.settings.mode,
        )
        if self.settings.mode == Mode.RESERVE:
            log.warning(
                "reserve mode is enabled — this is unsupported and may breach Trafikverket's "
                "terms; use at your own risk (see the README disclaimer)"
            )
        while True:
            try:
                if self._client is None:
                    self.start()
                if not self.resolved:
                    self.resolve()
                matches = self.poll_once()
            except SessionExpiredError as exc:
                log.warning("%s", exc)
                self._reauth()
                self.resolved = []  # re-resolve targets against the refreshed session
                continue  # check immediately, don't wait a full interval
            except httpx.HTTPError as exc:
                log.warning("transient error, will retry: %s", exc)
            else:
                fresh = self.seen.take_new(matches)
                log.info(
                    "checked %d target(s): %d slot(s) in range, %d new",
                    len(self.resolved),
                    len(matches),
                    len(fresh),
                )
                if fresh and self.handle(fresh):
                    log.info("action complete — stopping")
                    return
            time.sleep(self._interval())

    # -- re-authentication -------------------------------------------------

    def _reauth(self) -> None:
        """Block until a fresh session arrives, self-healing in place.

        Path 1 (always on): watch for a session written by ``slotsnipe login``.
        Path 2 (``reauth_open_bankid_on_phone``): also push a tappable BankID deeplink
        and poll that order, so you can sign from your phone when away from the computer.
        """
        log.warning("BankID session expired — awaiting re-auth")
        baseline = self._mtime()
        use_phone = self.settings.reauth_open_bankid_on_phone
        if not use_phone:
            self._notify_reauth_needed()
        order: BankIdOrder | None = None
        order_client: httpx.Client | None = None
        next_push = 0.0
        try:
            while True:
                now = time.monotonic()
                # (re)issue a fresh order + phone push before the previous expires
                if use_phone and order is None and now >= next_push:
                    order_client, order = self._issue_reauth_order(order_client)
                    next_push = now + _REISSUE_SECONDS

                # Path 1: a fresh session file (from `login`, or a completed phone order)
                current = self._mtime()
                if current != baseline:
                    baseline = current
                    if self._adopt():
                        self._notify_back_online()
                        return

                # Path 2: the BankID order we pushed to the phone completed
                if order is not None and order_client is not None:
                    order = self._poll_reauth(order_client, order)

                time.sleep(_REAUTH_POLL_SECONDS)
        finally:
            if order_client is not None:
                order_client.close()

    def _notify_reauth_needed(self) -> None:
        """Push a plain re-login alert (no phone deeplink)."""
        dispatch(
            self.notifiers,
            Notification(
                title="🔐 SlotSnipe: re-login needed",
                message="BankID session expired. Run `slotsnipe login` and scan the QR to resume.",
                priority=5,
            ),
        )

    def _poll_reauth(self, order_client: httpx.Client, order: BankIdOrder) -> BankIdOrder | None:
        """Poll the pushed order once. On success write the session (Path 1 adopts it)."""
        try:
            result = bankid.poll(order_client, order)
        except httpx.HTTPError as exc:
            log.warning("re-auth poll failed, will re-issue: %s", exc)
            return None
        if result.completed:
            bankid.save(order_client, self.settings.session_file)
            return None
        if result.failed:
            return None
        return order

    def _issue_reauth_order(
        self, previous: httpx.Client | None
    ) -> tuple[httpx.Client, BankIdOrder]:
        if previous is not None:
            previous.close()
        client = bankid.new_client()
        order = bankid.begin(client)
        dispatch(
            self.notifiers,
            Notification(
                title="🔐 SlotSnipe: tap to re-login with BankID",
                message=(
                    "Session expired. Tap this notification to open BankID on your phone "
                    "and sign — or run `slotsnipe login` and scan the QR."
                ),
                url=order.app_link,
                priority=5,
            ),
        )
        return client, order

    def _adopt(self) -> bool:
        """Try to (re)load a working client from the session file."""
        try:
            client, identity = self._connect()
        except (SessionExpiredError, httpx.HTTPError):
            return False
        self.close()
        self._client, self._identity = client, identity
        return True

    def _notify_back_online(self) -> None:
        log.info("re-auth complete — resuming")
        dispatch(
            self.notifiers,
            Notification(
                title="✅ SlotSnipe: back online",
                message="BankID session renewed — monitoring resumed.",
                priority=3,
            ),
        )

    def _mtime(self) -> float:
        path = self.settings.session_file
        return path.stat().st_mtime if path.exists() else 0.0

    def _interval(self) -> float:
        base = self.settings.poll_interval_seconds
        return base + random.uniform(-_JITTER * base, _JITTER * base)  # noqa: S311
