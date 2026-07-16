"""SlotSnipe command-line interface (``click`` + ``rich-click`` + ``rich``).

Decorators come from ``click`` (well-typed); rich rendering is opted in via
rich-click's :class:`RichGroup` / :class:`RichCommand` command classes and its
global style config, giving colourful help + error panels without the strict-typing
cost of rich-click's own decorator wrappers.
"""

import logging
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

import click
import rich_click
from pydantic import ValidationError
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table
from rich_click import RichCommand, RichGroup

from slotsnipe.client import TrafikverketClient
from slotsnipe.models import NamedRef
from slotsnipe.monitor import Monitor
from slotsnipe.notify import Notification, build_notifiers, dispatch
from slotsnipe.qrlogin import login_qr
from slotsnipe.reference import ResolutionError, available_options, eligible_licences
from slotsnipe.session import Session, SessionExpiredError
from slotsnipe.settings import Settings, load_settings

console = Console()

# rich-click: colourful help/usage panels + pretty error rendering.
rich_click.rich_click.USE_RICH_MARKUP = True
rich_click.rich_click.SHOW_ARGUMENTS = True
rich_click.rich_click.STYLE_OPTION = "bold cyan"
rich_click.rich_click.STYLE_ARGUMENT = "bold cyan"
rich_click.rich_click.STYLE_SWITCH = "bold green"
rich_click.rich_click.STYLE_ERRORS_SUGGESTION = "magenta italic"
rich_click.rich_click.ERRORS_SUGGESTION = "Try running the '--help' flag for more information."
rich_click.rich_click.MAX_WIDTH = 100

# Expected, user-facing failures — turned into a clean red panel, never a traceback.
_HANDLED = (SessionExpiredError, ResolutionError, FileNotFoundError, ValidationError)

_CONFIG_ENVVAR = "SLOTSNIPE_CONFIG"
_SESSION_ENVVAR = "SLOTSNIPE_SESSION_FILE"

# Shared options, defined once and reused across commands.
_config_option = click.option(
    "-c",
    "--config",
    "config",
    type=click.Path(dir_okay=False, path_type=Path),
    default="config.yaml",
    show_default=True,
    envvar=_CONFIG_ENVVAR,
    help="Path to your `config.yaml`.",
)
_verbose_option = click.option(
    "-v", "--verbose", is_flag=True, default=False, help="Enable debug logging."
)


class _CliError(click.ClickException):
    """A handled, user-facing error (rendered by rich-click); exits with code 2."""

    exit_code = 2


def _setup_logging(*, verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(console=console, rich_tracebacks=True, show_path=False)],
    )
    # Never let HTTP internals log request headers (they contain session cookies).
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


@contextmanager
def _guard() -> Generator[None]:
    """Turn expected errors into a clean, red, exit-code-2 message."""
    try:
        yield
    except _HANDLED as exc:
        raise _CliError(str(exc)) from exc


@contextmanager
def _client(config: Path) -> Generator[tuple[Settings, TrafikverketClient]]:
    """Load settings + an authenticated client (errors surfaced via :func:`_guard`)."""
    settings = load_settings(config)
    with TrafikverketClient(Session.load(settings.session_file)) as client:
        yield settings, client


def _join(items: Sequence[NamedRef]) -> str:
    return ", ".join(item.name or str(item.id) for item in items) or "[dim](none)[/dim]"


@click.group(cls=RichGroup, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name="slotsnipe")
def app() -> None:
    """Monitor & reserve Swedish driving-test slots on Trafikverket."""


@app.command(cls=RichCommand)
@click.option(
    "--session",
    "session_file",
    type=click.Path(dir_okay=False, path_type=Path),
    default="data/session.json",
    show_default=True,
    envvar=_SESSION_ENVVAR,
    help="Where to read/write the cached BankID session.",
)
@click.pass_context
def login(ctx: click.Context, session_file: Path) -> None:
    """Log in once with BankID via a QR shown in this terminal; scan with your phone."""
    if not login_qr(session_file):
        ctx.exit(1)


@app.command(cls=RichCommand)
@_config_option
def eligible(config: Path) -> None:
    """List the licences you're currently eligible to book, with their exam types."""
    with _guard(), _client(config) as (_, client):
        rows = eligible_licences(client, client.licence_information())
        if not rows:
            console.print("[yellow]You're not eligible to book any licence's exam.[/yellow]")
            return
        table = Table(
            "Licence",
            "Description",
            "Exam types you can book",
            title="Eligible licences",
            caption="Put a Licence code + one Exam type into a config target (licence: / exam:).",
        )
        for licence, exams in rows:
            exam_lines = [f"[bold]{exam.name or '?'}[/bold]" for exam in exams]
            exam_cell = "\n".join(exam_lines) or "[dim](none)[/dim]"
            code = f"[bold]{licence.name or '?'}[/bold]"
            table.add_row(code, licence.description or "", exam_cell)
        console.print(table)


@app.command(cls=RichCommand)
@_config_option
@click.option("--licence", help="Licence name from `eligible` (defaults to first target).")
@click.option("--exam", help="Exam type from `eligible` (defaults to first target).")
def options(config: Path, licence: str | None, exam: str | None) -> None:
    """List bookable locations / vehicle types / languages for a licence + exam."""
    with _guard(), _client(config) as (settings, client):
        first = settings.targets[0] if settings.targets else None
        chosen_licence = licence or (first.licence if first else None)
        chosen_exam = exam or (first.exam if first else None)
        if chosen_licence is None or chosen_exam is None:
            msg = "No target in config — pass --licence and --exam."
            raise ResolutionError(msg)
        info = available_options(client, client.licence_information(), chosen_licence, chosen_exam)
        table = Table("Category", "Available", title=f"Options for {chosen_licence}/{chosen_exam}")
        table.add_row("Locations", _join(info.locations))
        table.add_row("Vehicle types", _join(info.vehicle_types))
        table.add_row("Languages", _join(info.languages))
        console.print(table)


@app.command(cls=RichCommand)
@_config_option
def reservations(config: Path) -> None:
    """List your active reservations (15-min holds)."""
    with _guard(), _client(config) as (_, client):
        rows = client.active_reservations()
        if not rows:
            console.print("[yellow]No active reservations.[/yellow]")
            return
        table = Table("Examination id", "Details", title="Active reservations")
        for reservation in rows:
            table.add_row(str(reservation.examination_id), reservation.describe())
        console.print(table)


@app.command(cls=RichCommand)
@_config_option
@click.option("--id", "examination_id", help="Cancel one reservation by examination id.")
@click.option("--all", "cancel_all", is_flag=True, default=False, help="Cancel ALL reservations.")
@click.pass_context
def unreserve(
    ctx: click.Context, config: Path, examination_id: str | None, *, cancel_all: bool
) -> None:
    """Cancel a reservation (`--id X`) or undo all active reservations (`--all`)."""
    with _guard(), _client(config) as (_, client):
        if cancel_all:
            ids = [r.examination_id for r in client.active_reservations() if r.examination_id]
            if not ids:
                console.print("[yellow]No active reservations to cancel.[/yellow]")
                return
            client.cancel_all_reservations(ids)
            console.print(f"[green]Cancelled {len(ids)} reservation(s).[/green]")
        elif examination_id:
            eid: int | str = int(examination_id) if examination_id.isdigit() else examination_id
            client.cancel_reservation(eid)
            console.print(f"[green]Cancelled reservation {examination_id}.[/green]")
        else:
            console.print("[red]Pass --id <examinationId> or --all.[/red]")
            ctx.exit(2)


@app.command(cls=RichCommand)
@_config_option
@_verbose_option
def check(config: Path, *, verbose: bool) -> None:
    """Resolve targets and do a single availability poll; print matches (no booking)."""
    _setup_logging(verbose=verbose)
    with _guard():
        settings = load_settings(config)
        with Monitor(settings, []) as monitor:
            monitor.start()
            monitor.resolve()
            matches = monitor.poll_once()
        if not matches:
            console.print("[yellow]No slots in your date range right now.[/yellow]")
            return
        table = Table("Available slot", title=f"{len(matches)} match(es) in range")
        for match in matches:
            table.add_row(match.describe())
        console.print(table)


@app.command(cls=RichCommand)
@_config_option
@_verbose_option
def run(config: Path, *, verbose: bool) -> None:
    """Run the monitor loop; re-auths in place (phone link / login) on expiry."""
    _setup_logging(verbose=verbose)
    with _guard():
        settings = load_settings(config)
        with Monitor(settings, build_notifiers(settings.notify)) as monitor:
            monitor.run_forever()


@app.command("notify-test", cls=RichCommand)
@_config_option
def notify_test(config: Path) -> None:
    """Send a test notification to your ntfy topic."""
    with _guard():
        settings = load_settings(config)
        dispatch(
            build_notifiers(settings.notify),
            Notification(title="✅ SlotSnipe test", message="Your notifications are working."),
        )
    console.print("[green]Sent.[/green]")


if __name__ == "__main__":
    app()
