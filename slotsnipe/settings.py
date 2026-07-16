"""Configuration via pydantic-settings.

A YAML file supplies the searchable options (targets, mode, ntfy topic); environment
variables supply secrets and deployment overrides (``SLOTSNIPE_`` prefix, ``__``
nesting). Human-friendly names — licence "B", exam "Körprov", locations — are kept as
plain strings and matched to numeric API ids at runtime by :mod:`slotsnipe.reference`.
They are intentionally *not* hardcoded enums: the licence/exam/location catalogues are
large, licence-specific, and drift over time (commercial exams alone include "YK Buss
Del 1", "ADR Tank", …), so we validate against live API reference data instead. Run
``slotsnipe eligible`` / ``slotsnipe options`` to discover the exact names.
"""

from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

NtfyPriority = Literal[1, 2, 3, 4, 5]


class Mode(StrEnum):
    """What to do when a matching slot is found."""

    NOTIFY = "notify"
    RESERVE = "reserve"


class Target(BaseModel):
    """One search target: a licence + exam at some locations within a date range.

    ``licence`` / ``exam`` / ``locations`` / ``vehicle`` / ``language`` are the
    human names shown by ``slotsnipe eligible`` and ``slotsnipe options``; they are
    resolved to API ids at runtime (case-insensitive, with a helpful error listing
    the valid names if one doesn't match).
    """

    licence: str
    exam: str
    locations: list[str]
    date_from: date
    date_to: date
    vehicle: str | None = None
    language: str | None = None


class NtfySettings(BaseModel):
    """ntfy push configuration (the sole notification channel)."""

    topic: str
    server: str = "https://ntfy.sh"
    token: str | None = None
    priority: NtfyPriority = 5


class Settings(BaseSettings):
    """Top-level application configuration (YAML file + env vars)."""

    model_config = SettingsConfigDict(
        env_prefix="SLOTSNIPE_",
        env_nested_delimiter="__",
        extra="ignore",
    )

    targets: list[Target]
    notify: NtfySettings
    mode: Mode = Mode.NOTIFY
    poll_interval_seconds: int = 180
    session_file: Path = Path("/data/session.json")
    # When the session expires, make the re-login push tappable to open the BankID
    # app on your phone and sign there (for when you're away from the computer).
    # If false, the push just tells you to run `slotsnipe login`.
    reauth_open_bankid_on_phone: bool = True

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Order the config sources: env/secrets override the YAML file."""
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            file_secret_settings,
            YamlConfigSettingsSource(settings_cls),
        )


def load_settings(config_path: Path) -> Settings:
    """Load and validate configuration from a YAML file plus environment secrets."""
    if not config_path.exists():
        msg = f"Config not found: {config_path}"
        raise FileNotFoundError(msg)
    Settings.model_config["yaml_file"] = config_path
    # pydantic-settings populates required fields from the YAML/env sources, which
    # pyright can't see statically.
    return Settings()  # pyright: ignore[reportCallIssue]
