import textwrap
from pathlib import Path

import pytest

from slotsnipe.settings import load_settings

CONFIG = textwrap.dedent(
    """
    mode: reserve
    poll_interval_seconds: 90
    targets:
      - licence: B
        exam: Körprov
        locations: [Farsta]
        date_from: 2026-07-20
        date_to: 2026-09-30
    notify:
      topic: slotsnipe-test
    """
)


def _write(tmp_path: Path, config: str = CONFIG) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(config, encoding="utf-8")
    return path


def test_load_settings(tmp_path: Path) -> None:
    settings = load_settings(_write(tmp_path))
    assert settings.mode == "reserve"
    assert settings.poll_interval_seconds == 90
    assert settings.notify.topic == "slotsnipe-test"
    assert settings.notify.server == "https://ntfy.sh"
    assert settings.reauth_open_bankid_on_phone is True
    assert settings.targets[0].licence == "B"


def test_reauth_option_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLOTSNIPE_REAUTH_OPEN_BANKID_ON_PHONE", "false")
    settings = load_settings(_write(tmp_path))
    assert settings.reauth_open_bankid_on_phone is False


def test_env_overrides_yaml(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SLOTSNIPE_NOTIFY__TOPIC", "from-env")
    monkeypatch.setenv("SLOTSNIPE_NOTIFY__TOKEN", "tk_secret")

    settings = load_settings(_write(tmp_path))
    assert settings.notify.topic == "from-env"
    assert settings.notify.token == "tk_secret"


def test_missing_topic_raises(tmp_path: Path) -> None:
    config = CONFIG.replace("topic: slotsnipe-test", "server: https://ntfy.sh")
    with pytest.raises(ValueError, match="topic"):
        load_settings(_write(tmp_path, config))
