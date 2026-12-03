# asterisk-phone-management

[![CI](https://github.com/xanderboy2001/asterisk-phone-management/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/xanderboy2001/asterisk-phone-management/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/xanderboy2001/asterisk-phone-management)](https://github.com/xanderboy2001/asterisk-phone-management/releases/latest)
![Python](https://img.shields.io/badge/python-3.11%2B-blue?logo=python&logoColor=white)
![Coverage](https://img.shields.io/badge/coverage-100%25-brightgreen)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue)](LICENSE)

[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![ty](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ty/main/assets/badge/v0.json)](https://github.com/astral-sh/ty)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-fe5196?logo=conventionalcommits&logoColor=white)](https://www.conventionalcommits.org/)

A Python CLI, web UI, and REST API for managing Asterisk PBX phones: register, replace, and remove Cisco SIP phones, search configs, reset voicemail PINs, edit caller IDs, toggle call forwarding, and reboot phones.

It edits the standard Asterisk configuration files (`sip.conf`, `extensions.conf`, `voicemail.conf`) and the Cisco `.cnf.xml` provisioning files served over TFTP. Every change is backed up first and rolled back if anything fails.

> [!WARNING]
> Login is optional and off by default. Without it, anyone who can reach the port can reboot phones, reset voicemail PINs, and change call routing. Always set `ASTERISK_CLI_ALLOWED_NETWORKS`, and set `ASTERISK_CLI_WEB_AUTH=basic` if more than your team can reach the server. Basic auth over plain HTTP sends the password unencrypted, so use HTTPS if the login matters.

## How it works

```mermaid
flowchart LR
  CLI["CLI (menu)"] --> Services
  Web["Web UI (NiceGUI)"] --> Services
  API["REST API (FastAPI)"] --> Services
  Services -- changes --> Tx["Locked transaction<br/>backup + rollback"]
  Tx --> Conf["sip.conf<br/>extensions.conf<br/>voicemail.conf"]
  Tx --> Xml["SEP&lt;MAC&gt;.cnf.xml<br/>(TFTP)"]
  Services -. "asterisk -rx" .-> Asterisk[(Asterisk)]
  Services -. ssh .-> Phone[Cisco phone]
```

All three front ends call the same service layer, so a change made from the web UI is checked and written the same was as one made from the CLI. Only one change runs at a time across every process.

## Features

| Feature                                        | CLI | Web UI | API |
| ---------------------------------------------- | :-: | :----: | :-: |
| Search by extension, MAC address, or caller ID | ✅  |   ✅   | ✅  |
| Register a new phone (with optional voicemail) | ✅  |        |     |
| Replace a phone (swap MAC address)             | ✅  |        |     |
| Remove a phone                                 | ✅  |        |     |
| Reset a voicemail PIN                          | ✅  |   ✅   |     |
| Edit a caller ID                               | ✅  |   ✅   |     |
| Toggle call forwarding                         | ✅  |   ✅   |     |
| Reboot a phone over SSH                        | ✅  |   ✅   |     |
| View active calls                              | ✅  |        |     |
| Edit config files in `$EDITOR`                 | ✅  |        |     |
| Reload Asterisk modules                        | ✅  |        |     |

## Requirements

- Python 3.11 or later on the server
- [uv](https://docs.astral.sh/uv/) on the development machine only; the server installs with `pip`
- Asterisk using `chan_sip` (`sip.conf`), with the `asterisk` CLI available on the host
- Cisco SIP phones provisioned over TFTP with `SEP<MAC>.cnf.xml` files
- A provisioning template named `SEP0000000.cnf.xml` in the TFTP directory, containing the placeholders `--EXTENNUMBER--`, `--SEPMAC--`, and `--SIPSECRET--` (in the line's `<authPassword>` element)
- Write access to the Asterisk config directory and the TFTP directory
- `ssh` on the host, for rebooting phones

## Installation

Each [release](https://github.com/xanderboy2001/asterisk-phone-management/releases) includes a wheel, a `requirements-prod.txt` with pinned, hashed dependencies, and a `SHA256SUMS` file. The server needs Python 3.11 or later; it doesn't need uv.

Download the release files to the server, check them, and install into a virtual environment:

```bash
sha256sum --check --ignore-missing SHA256SUMS
python3 -m venv /opt/asterisk-phone-management/venv
/opt/asterisk-phone-management/venv/bin/pip install --require-hashes -r requirements-prod.txt
/opt/asterisk-phone-management/venv/bin/pip install --no-deps asterisk_phone_management-*.whl
```

Replace `python3` with the interpreter you installed if the system one is older than 3.11, for example `/opt/python3.15/bin/python3.15`.

Run the CLI and web UI from the virtual environment:

```bash
/opt/asterisk-phone-management/venv/bin/menu
/opt/asterisk-phone-management/venv/bin/uvicorn asterisk_phone_management.api.app:create_app --factory --host <server-internal-ip> --port 8000
```

To upgrade, download the new release and repeat the two `pip install` commands.

### From source

For development, or to build the release files yourself:

```bash
git clone https://github.com/xanderboy2001/asterisk-phone-management.git
cd asterisk-phone-management
uv sync
uv build --wheel
uv export --no-dev --no-emit-project -o requirements-prod.txt
```

## Configuration

Configuration is loaded lazily through `core.settings.get_settings()` and cached for the lifetime of the process. Environment variables override values in a `.env` file in the working directory; unrelated dotenv keys are ignored. Reading dotenv does not copy its values into the process environment. Restart the CLI or server after changing configuration. Tests can set environment variables and call `get_settings.cache_clear()` to reload configuration in one place, without patching individual service modules.

Imports do not load dotenv, read the forwarding roster, configure logging, or mount the UI. The CLI configures logging in `main()`; the server configures it at application startup. The web entry point is the `create_app()` factory, not a module-level `app` object. The forwarding roster is read when its CLI prompt or web page is opened.

| Variable                            | Default                                               | Purpose                                                                                       |
| ----------------------------------- | ----------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `ASTERISK_CLI_ETC`                  | `/etc/asterisk`                                       | Asterisk configuration directory                                                              |
| `ASTERISK_CLI_TFTPBOOT`             | `/var/lib/tftpboot`                                   | TFTP directory with `.cnf.xml` files                                                          |
| `ASTERISK_CLI_PHONE_SSH_USER`       | _Required for reboot_                                 | SSH username for rebooting phones                                                             |
| `ASTERISK_CLI_PHONE_SSH_PASS`       | _Required for reboot_                                 | SSH password for rebooting phones                                                             |
| `ASTERISK_CLI_CALL_FORWARDING_FILE` | `/etc/asterisk-phone-management/call_forwarding.toml` | Call forwarding roster                                                                        |
| `ASTERISK_CLI_FORWARDING_GATEWAY`   | _Required for call forwarding_                        | SIP peer that forwarded calls go through, e.g. `cisco_vg`                                     |
| `ASTERISK_CLI_ALLOWED_NETWORKS`     | _None (allow all)_                                    | Comma-separated networks allowed to use the web UI and API                                    |
| `ASTERISK_CLI_WEB_AUTH`             | `none`                                                | `none` or `basic` (one shared login)                                                          |
| `ASTERISK_CLI_WEB_USER`             | _Required for basic_                                  | Shared login username                                                                         |
| `ASTERISK_CLI_WEB_PASSWORD`         | _Required for basic_                                  | Shared login password                                                                         |
| `ASTERISK_CLI_LOCK_FILE`            | `/etc/asterisk/.asterisk-phone-management.lock`       | Lock that stops the CLI and web UI from editing at once                                       |
| `ASTERISK_CLI_SIP_SECRET_MODE`      | `random`                                              | `random` for a new random SIP password per phone, or `mac` for the legacy `SEP<MAC>` password |
| `EDITOR`                            | _None (tries nvim, vim, nano)_                        | Editor for **Edit System Files**; may include arguments, e.g. `code --wait`                   |

> [!IMPORTANT]
> Phone reboots need ASTERISK_CLI_PHONE_SSH_USER and ASTERISK_CLI_PHONE_SSH_PASS.
> There are no defaults. Use credentials you've changed from the phones' factory values.

### Call forwarding roster

Users who can have call forwarding toggled are listed in a TOML file. Copy the example and edit it:

```bash
sudo mkdir -p /etc/asterisk-phone-management
sudo cp call_forwarding.example.toml /etc/asterisk-phone-management/call_forwarding.toml
```

```toml
[[users]]
name = "Jane Example"
extension = "1001"
forwarding_number = "15555550100"
```

If the file is missing, the call forwarding menu reports that no users are configured.

## Usage

### CLI

```bash
uv run menu          # interactive menu
uv run menu -v       # with debug logging
```

### Web UI and API

```bash
uv run uvicorn asterisk_phone_management.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

- Web UI: `http://127.0.0.1:8000/`
- API docs: `http://127.0.0.1:8000/docs`

API endpoints:

| Method | Path                                       | Description                    |
| ------ | ------------------------------------------ | ------------------------------ |
| `GET`  | `/api/v1/search/extension/{extension}`     | Find a 4-digit extension       |
| `GET`  | `/api/v1/search/mac_address/{mac_address}` | Find a MAC address             |
| `GET`  | `/api/v1/search/caller_id/{caller_id}`     | Find a caller ID in `sip.conf` |

After a change in the web UI is saved, the affected Asterisk module is reloaded automatically: `voicemail reload` for PIN resets, `sip reload` for caller ID edits, and `dialplan reload` for call forwarding. If the reload fails (for example, Asterisk isn't running), the change stays saved and the page shows a warning; run **Reload Asterisk** from the CLI to apply it. The web app's user needs permission to run `asterisk -rx`.

Changes made from the CLI still need **Reload Asterisk** from the menu, so you can make several changes and reload once.

## Voicemail PIN resets

A reset from the web UI always sets the PIN to the mailbox's extension number. For example, resetting extension 1234 sets its PIN to `1234`. This is deliberate: the help desk can tell the user their temporary PIN without anyone choosing or reading out a new one. The confirmation dialog and the success message both state the new PIN.

Because an extension-number PIN is easy to guess, tell the user to change it the next time they check voicemail. The CLI's **Reset Voicemail Password** offers the extension number as the default but lets the operator type a different PIN.

## SIP passwords

Each phone registered or replaced by this tool gets its own random SIP password. It's written to the phone's section in `sip.conf` and to its `.cnf.xml` through the `--SIPSECRET--` placeholder. If the template doesn't contain that placeholder, registering or replacing a phone stops before anything is changed.

The `.cnf.xml` files are served over TFTP, which has no authentication, so anyone who can reach the TFTP server can read a phone's password. Keep phones and the TFTP server on an isolated voice network, and restrict each peer with `permit=` and `deny=` in `sip.conf`.

To keep the legacy format, set `ASTERISK_CLI_SIP_SECRET_MODE=mac`. New and replaced phones then get `secret=SEP<MAC>`, as before, and the template doesn't need `--SIPSECRET--`. Anyone who knows a phone's MAC address can work out that password, so use this only while you move phones over, and keep the voice network isolated.

## Backups

Before every change, each affected config file is copied to a `backup/` folder next to it (for example, `/etc/asterisk/backup/`). If the change fails, the originals are restored automatically. Old backups aren't removed, so prune the folder periodically.

The backup folder is created with mode `0700` and each backup with `0600`, because backups contain SIP secrets and voicemail PINs. An existing folder with wider permissions is tightened the next time a backup is made.

## Development

```bash
uv sync
uv run pre-commit install --install-hooks

uv run ruff check .
uv run ruff format .
uv run ty check
uv run pytest
```

Tests run against temporary copies of the config files and never touch a real Asterisk installation. They run in random order, and CI fails if line or branch coverage drops below 100%.

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/).

### Releasing

1. Find the next version from the commits since the last tag. `fix` commits give a patch release, and `feat` commits give a minor one:

  ```bash
  uv run git-cliff --bumped-version
  ```

2. On a `release/vX.Y.Z` branch, set the version and add the new section to [CHANGELOG.md](CHANGELOG.md), then edit the generated entries by hand:

  ```bash
  uv version X.Y.Z
  uv run git-cliff --unreleased --tag vX.Y.Z --prepend CHANGELOG.md
  ```

3. Commit with `chore(release): X.Y.Z`, open a PR, and merge it.
4. Tag the merge commit on `main` and push the tag:

  ```bash
  git switch main && git pull
  git tag -a vX.Y.Z -m "Release X.Y.Z"
  git push origin vX.Y.Z
  ```

5. The **Release** workflow checks that the tag matches `pyproject.toml`, runs the checks, builds the wheel, and publishes a GitHub release with the files listed under [Installation](#installation).

Don't run `git-cliff -o CHANGELOG.md` after editing entries by hand; it regenerates the whole file and drops the edits.

Versions follow [Semantic Versioning](https://semver.org): plain `MAJOR.MINOR.PATCH`, one step after the latest release. A pre-commit hook and CI reject any other version, and the Release workflow rejects a tag that doesn't bump it.

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for what changed in each release.

## Security

See [SECURITY.md](SECURITY.md) for how to report a vulnerability.

## License

Copyright (C) 2026 Alexander Christian

This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. See [LICENSE](LICENSE) for the full text.
