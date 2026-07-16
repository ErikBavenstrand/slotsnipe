"""In-container BankID login (path B): render the animated QR in the terminal.

Pure HTTP, no browser — works inside the Docker container. You scan the QR with the
BankID app on your phone (the "other device" mode). A :class:`rich.live.Live` display
redraws the refreshed QR in place (no scroll drift) and erases it when done, so the
final status prints on a clean screen.
"""

import io
import time
from pathlib import Path
from typing import Any

import qrcode
from rich.align import Align
from rich.console import Console
from rich.live import Live
from rich.panel import Panel

from slotsnipe import bankid

console = Console()


def _qr_ascii(data: str) -> str:
    qr: Any = qrcode.QRCode(border=1)  # pyright: ignore[reportUnknownMemberType]  # no stubs
    qr.add_data(data)
    qr.make(fit=True)
    buffer = io.StringIO()
    qr.print_ascii(out=buffer, invert=True)
    return buffer.getvalue()


def _panel(qr_code: str) -> Panel:
    return Panel(
        Align.center(_qr_ascii(qr_code).rstrip("\n")),
        title="Scan with the BankID app",
        subtitle="open BankID → scan QR, keep this window open",
        border_style="cyan",
        padding=(1, 2),
    )


def login_qr(session_file: Path, timeout_s: int = 240, poll_s: float = 1.5) -> bool:
    """Show a BankID QR in the terminal, poll until authenticated, save session."""
    with bankid.new_client() as client:
        order = bankid.begin(client)
        deadline = time.monotonic() + timeout_s
        result: bankid.BankIdPoll | None = None
        # transient=True erases the QR on exit; vertical_overflow="visible" keeps the
        # whole (scannable) code on screen even in a short window.
        with Live(
            _panel(order.qr_code),
            console=console,
            transient=True,
            auto_refresh=False,
            vertical_overflow="visible",
        ) as live:
            live.refresh()
            while time.monotonic() < deadline:
                time.sleep(poll_s)
                result = bankid.poll(client, order)
                if result.qr_code:
                    live.update(_panel(result.qr_code), refresh=True)
                if result.completed or result.failed:
                    break

        if result is not None and result.completed:
            bankid.save(client, session_file)
            console.print(f"[green]✅ Logged in. Session saved to {session_file}[/green]")
            return True
        if result is not None and result.failed:
            console.print(f"[red]❌ BankID {result.status}. Try again.[/red]")
            return False
        console.print("[red]❌ Timed out waiting for BankID. Nothing saved.[/red]")
        return False
