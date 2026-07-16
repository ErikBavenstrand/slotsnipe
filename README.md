# SlotSnipe

[![CI](https://github.com/ErikBavenstrand/slotsnipe/actions/workflows/ci.yml/badge.svg)](https://github.com/ErikBavenstrand/slotsnipe/actions/workflows/ci.yml)
[![Publish image](https://github.com/ErikBavenstrand/slotsnipe/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/ErikBavenstrand/slotsnipe/actions/workflows/docker-publish.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with pyright](https://microsoft.github.io/pyright/img/pyright_badge.svg)](https://github.com/microsoft/pyright)

Watches [Trafikverket](https://fp.trafikverket.se/Boka/ng/) for Swedish driving-test
(körprov) / theory-test (kunskapsprov) slots matching your licence, locations and date
range, and sends a phone push (via [ntfy](https://ntfy.sh)) when one appears. Talks to
Trafikverket's JSON API directly — no browser at runtime.

- **BankID required** — Trafikverket needs an authenticated session even to read
  availability. Log in once (QR); it re-auths ~hourly (a phone tap).
- **It alerts; you book.** The default `notify` mode only sends a push — you complete the
  booking yourself. See the [disclaimer](#-disclaimer--terms-of-use) before anything else.

## ⚠️ Disclaimer & terms of use

SlotSnipe is an **independent, unofficial** project. It is **not affiliated with, endorsed
by, or connected to Trafikverket or BankID** in any way. It is provided **"as is", without
warranty of any kind** — see [LICENSE](LICENSE).

**`reserve` mode must not be used — under any circumstances.** Automating the placement of
holds/bookings on Trafikverket may breach Trafikverket's terms of service and/or applicable
law. The `reserve` capability exists only for technical completeness and is **not supported
for use**. If you enable it you do so entirely **at your own risk and on your own sole legal
responsibility**, and the author accepts **no liability whatsoever** for any consequences
(including but not limited to account suspension, lost bookings, fees, or legal action).

By using this software you agree that:

- You use it **only** to be *notified* of availability (`mode: notify`) and complete any
  booking yourself, manually, in Trafikverket's official app/website.
- You alone are responsible for complying with Trafikverket's terms and all applicable laws.
- The author is not liable for any use or misuse of this software, in any mode.

## Prerequisites

Run it with **one** of:

- [Docker](https://docs.docker.com/get-docker/) + Compose v2 — background, auto-restart.
- [uv](https://docs.astral.sh/uv/getting-started/installation/) — foreground; fetches Python 3.12 itself.

On your phone: **BankID**, and **ntfy** ([iOS](https://apps.apple.com/app/ntfy/id1625396347)
/ [Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy)) subscribed to a
private topic.

## Setup

Commands shown for Docker; the uv form is `uv run slotsnipe <cmd>` (drop `docker compose run --rm`).

```bash
cp config.example.yaml config.yaml               # set notify.topic to your ntfy topic
docker compose build                             # or use a prebuilt image (see below)
docker compose run --rm slotsnipe login          # BankID QR → scan; session saved to ./data
docker compose run --rm slotsnipe eligible       # valid licence / exam names for your account
docker compose run --rm slotsnipe options        # valid location / vehicle / language names
#  → edit config.yaml `targets` with the exact names above
docker compose run --rm slotsnipe notify-test    # verify the push
docker compose up -d                             # start (docker compose logs -f to watch)
```

## Configuration

`config.yaml` — human names are resolved to API ids at runtime and validated against
`eligible`/`options`:

```yaml
mode: notify                       # notify | reserve
poll_interval_seconds: 180         # keep >= 120
reauth_open_bankid_on_phone: true  # tap the re-login push to sign via BankID on the phone
targets:
  - licence: B                     # from `eligible`
    exam: Körprov                  # from `eligible` (Körprov = driving, Kunskapsprov = theory)
    locations: [Farsta, Sollentuna, Uppsala]   # from `options`
    vehicle: Manuell               # optional
    date_from: 2026-08-01
    date_to: 2026-12-31
notify:
  server: https://ntfy.sh
  topic: slotsnipe-CHANGE-ME       # your private topic
```

Any field is overridable via env (`SLOTSNIPE_` prefix, `__` nesting) — e.g.
`SLOTSNIPE_NOTIFY__TOKEN` for a protected topic; put secrets in `.env`. Session path is
`/data/session.json` in Docker (mounted volume), `data/session.json` locally.

## Commands

`docker compose run --rm slotsnipe <cmd>` or `uv run slotsnipe <cmd>`; `--help` on any.

| Command | Does |
|---|---|
| `login` | BankID login (terminal QR). |
| `eligible` | Licences + exam types you can book. |
| `options` | Valid locations / vehicles / languages for a licence + exam. |
| `notify-test` | Send a test push. |
| `check` | One poll now; print matches. No booking. |
| `run` | Monitor loop (the main command). |
| `reservations` | List active holds. |
| `unreserve` | Cancel a hold: `--all` or `--id <n>`. |

## Re-authentication

Sessions expire ~hourly (and may already be expired at startup); `run` never crashes on
this — it pushes a re-login alert and waits:

- `reauth_open_bankid_on_phone: true` (default) → tap the push to open BankID on the phone and sign.
- otherwise → run `login` again and scan the QR.

The new session lands in `./data`; the monitor reloads within seconds and pushes "✅ back online".

## Prebuilt image (ghcr.io)

`.github/workflows/docker-publish.yml` builds a multi-arch image and pushes to
`ghcr.io/erikbavenstrand/slotsnipe` on push to `main` / `v*` tags — free, public, no pull
rate limits, via the built-in `GITHUB_TOKEN`. Once the package is public:

```bash
echo "SLOTSNIPE_IMAGE=ghcr.io/erikbavenstrand/slotsnipe:latest" >> .env
docker compose pull && docker compose up -d
```

The image is code only — config stays external. `config.yaml`, `.env` and `./data` are
bind-mounted by Compose exactly as when building, and `login` / `eligible` / `options` /
`run` are the same commands (now off the pulled image). You still need the repo checkout for
`docker-compose.yml` + `config.example.yaml`. Without Compose, `docker run` with the same
mounts works:

```bash
docker run -d --name slotsnipe \
  -v "$PWD/config.yaml:/app/config.yaml:ro" -v "$PWD/data:/data" --env-file .env \
  ghcr.io/erikbavenstrand/slotsnipe:latest run
```

## Modes

| mode | behaviour |
|---|---|
| `notify` | Alert only — you book. The only supported mode. |
| `reserve` | **Prohibited — do not use** (see [disclaimer](#-disclaimer--terms-of-use)). Technically: places the ~15-min hold on the earliest match, alerts, then exits 0 (stays stopped under `restart: on-failure`). |

## Development

```bash
make setup     # uv sync
make check     # ruff (lint+format) + pyright + pytest
make fmt       # autofix + format
```

Package in `slotsnipe/`; Trafikverket endpoint knowledge isolated in `client.py` / `models.py`.
Stack: `click` + `rich-click` + `rich`, `pydantic-settings` (YAML + env). `occasion-bundles`
is modelled tolerantly (`extra="allow"`).
