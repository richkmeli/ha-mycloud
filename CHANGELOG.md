# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.1.9] - 2026-12-08

### Fixed

- Removed `min_ha_version` from the manifest: hassfest rejects the key, so the minimum Home Assistant version (2026.8.0) is declared only in `hacs.json`, which HACS enforces on installation.
- Fixed the ruff lint failure: `import asyncio` in `tests/test_coordinator.py` is now in the stdlib import section instead of the third-party section.

## [3.1.8] - 2026-12-08

### Added

- The repository is now licensed under the GNU General Public License v3 (GPLv3), aligning the fork with upstream `J-shw/ha-mycloud`.
- The manifest declares `min_ha_version` `2026.8.0`, so Home Assistant refuses to load the integration on older versions instead of failing at runtime.

### Changed

- The coordinator now fetches the 11 NAS endpoints concurrently with a single `asyncio.gather` under an overall 90-second timeout, instead of awaiting them one by one, so a slow endpoint no longer delays the whole poll.
- Topology changes now require two consecutive polls with the same new topology before the entry is reloaded, so transient disk, volume or network flaps do not trigger a reload.

### Fixed

- Login now accepts only the known OS5 session cookies (`PHPSESSID`, `fe97238703cba`, `ge41881ed8d9r`); an unknown cookie no longer authenticates a session.
- The XML parser rejects documents with a `DOCTYPE` or `ENTITY` declaration and documents larger than 1 MiB.
- Disks and volumes without an identifier now get unique fallback keys per index, instead of colliding with each other.
- Power actions run under the session lock and a dedicated power lock, and the safety-check response is parsed with the hardened XML parser.
- An `InvalidLoginError` from an optional endpoint is no longer swallowed: it propagates so the coordinator triggers re-authentication, and the retry after reconnect maps it to `ConfigEntryAuthFailed` as well.
