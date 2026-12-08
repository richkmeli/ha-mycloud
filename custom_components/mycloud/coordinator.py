"""Data update coordinator for the WD My Cloud integration."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any
from xml.etree.ElementTree import ParseError

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import MyCloudClient, status_code
from .const import (
    ACCOUNT_LOCKED_RETRY,
    ADMIN_SESSION_BUSY_RETRY,
    CONF_HOST,
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    FETCH_TIMEOUT,
)
from .entity import disk_key, volume_key
from .wdnas import (
    AccountLockedError,
    AdminSessionBusyError,
    InvalidLoginError,
    RequestFailedError,
)

_LOGGER = logging.getLogger(__name__)


class MyCloudCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll the NAS and keep the latest data for all entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: MyCloudClient,
    ) -> None:
        """Initialize the coordinator."""
        update_interval = entry.options.get(
            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
        )
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=update_interval),
            config_entry=entry,
            always_update=False,
        )
        self.client = client
        self.device_id: str | None = None
        self._entry = entry
        self._topology: (
            tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]] | None
        ) = None
        self._pending_topology: (
            tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]] | None
        ) = None

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch all data used by the entities."""
        session = self.client.session
        if session is None or getattr(session, "closed", False) is True:
            await self._async_reconnect()

        try:
            return await self._async_fetch()
        except InvalidLoginError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except ParseError as err:
            # Some firmware revisions answer an expired session with a login
            # HTML page instead of 401/403. Reconnect once and retry before
            # leaving the entities unavailable until the next reload.
            _LOGGER.debug("Malformed NAS response, reconnecting once: %s", err)
            return await self._async_reconnect_and_fetch()
        except RequestFailedError as err:
            if status_code(err) not in (401, 403):
                raise UpdateFailed(
                    translation_domain=DOMAIN,
                    translation_key="fetch_failed",
                    translation_placeholders={"error": str(err)},
                ) from err

            # The NAS invalidated the PHP session. Log in again once before
            # reporting a failure, otherwise every poll would require a reload.
            return await self._async_reconnect_and_fetch()
        except (TimeoutError, aiohttp.ClientError, OSError) as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={
                    "host": self._entry.data.get(CONF_HOST, ""),
                    "error": str(err),
                },
            ) from err
        except Exception as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="unexpected_fetch_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    async def _async_reconnect(self) -> None:
        """Reconnect and map login failures to coordinator errors."""
        try:
            await self.client.async_reconnect()
        except AccountLockedError as err:
            raise self._locked_failed(err) from err
        except AdminSessionBusyError as err:
            raise self._busy_failed(err) from err
        except InvalidLoginError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except RequestFailedError as err:
            if status_code(err) in (401, 403):
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="invalid_auth"
                ) from err
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="reconnect_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except Exception as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="reconnect_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    async def _async_reconnect_and_fetch(self) -> dict[str, Any]:
        """Reconnect once after a rejected or malformed response."""
        await self._async_reconnect()
        try:
            return await self._async_fetch()
        except InvalidLoginError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except RequestFailedError as err:
            if status_code(err) in (401, 403):
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="invalid_auth"
                ) from err
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="reauth_fetch_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except (TimeoutError, aiohttp.ClientError, OSError) as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={
                    "host": self._entry.data.get(CONF_HOST, ""),
                    "error": str(err),
                },
            ) from err
        except Exception as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="reauth_fetch_failed",
                translation_placeholders={"error": str(err)},
            ) from err

    def _busy_failed(self, err: Exception) -> UpdateFailed:
        """Return a delayed retry for the single admin session limitation."""
        _LOGGER.debug("NAS admin session busy: %s", err)
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="admin_session_busy",
            retry_after=ADMIN_SESSION_BUSY_RETRY,
        )

    def _locked_failed(self, err: Exception) -> UpdateFailed:
        """Return a delayed retry while the NAS blocks the account or IP."""
        _LOGGER.debug("NAS temporarily blocked the login: %s", err)
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="account_locked",
            retry_after=ACCOUNT_LOCKED_RETRY,
        )

    async def _async_fetch(self) -> dict[str, Any]:
        """Fetch the data set exposed to the entities.

        Optional endpoints are isolated: a failure in one of them must not make
        the whole integration unavailable. This also keeps newer firmware or a
        partially disabled NAS service from breaking the core sensors. The
        endpoints are fetched concurrently under one overall timeout, so a
        slow endpoint does not delay the whole poll.
        """
        async with asyncio.timeout(FETCH_TIMEOUT):
            results = await asyncio.gather(
                self.client.system_info(),
                self.client.system_status(),
                self.client.device_info(),
                self._async_optional(self.client.system_version),
                self._async_optional(self.client.alerts),
                self._async_optional(self.client.share_names),
                self._async_optional(self.client.network_info),
                self._async_optional(self.client.accounts),
                self._async_optional(self.client.cloud_access),
                self._async_optional(self.client.usb_info),
                self._async_optional(self.client.async_uptime),
                return_exceptions=True,
            )

        for result in results[:3]:
            if isinstance(result, BaseException):
                raise result

        data: dict[str, Any] = {
            "system_info": results[0],
            "system_status": results[1],
            "device_info": results[2],
            "system_version": self._optional_result(results[3]),
            "alerts": self._alerts_result(results[4]),
            "share_names": self._optional_result(results[5]),
            "network": self._optional_result(results[6]),
            "accounts": self._optional_result(results[7]),
            "cloud_access": self._optional_result(results[8]),
            "usb_info": self._optional_result(results[9]),
            "uptime": self._optional_result(results[10]),
        }

        self._async_check_topology(data)
        return data

    async def _async_optional(self, fetch):
        """Call an optional endpoint, returning None instead of failing.

        An InvalidLoginError is not hidden here: it propagates so the
        coordinator can trigger re-authentication for an expired session.
        """
        try:
            return await fetch()
        except (
            RequestFailedError,
            aiohttp.ClientError,
            TimeoutError,
            OSError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            IndexError,
            NameError,
            ParseError,
        ) as err:
            _LOGGER.debug("Optional NAS endpoint failed: %s", err)
            return None

    @staticmethod
    def _optional_result(result: Any) -> Any:
        """Return an optional endpoint result, or None when it failed.

        An InvalidLoginError propagates so the coordinator can trigger
        re-authentication instead of hiding an expired session.
        """
        if isinstance(result, InvalidLoginError):
            raise result
        if isinstance(result, BaseException):
            return None
        return result

    @staticmethod
    def _alerts_result(result: Any) -> list[dict[str, Any]] | None:
        """Return the alert list, or None when the NAS cannot provide it.

        Only a (count, list) tuple yields the alert list; anything else,
        including a failed endpoint, yields None. An InvalidLoginError
        propagates so the coordinator can trigger re-authentication.
        """
        if isinstance(result, InvalidLoginError):
            raise result
        if (
            isinstance(result, tuple)
            and len(result) == 2
            and isinstance(result[1], list)
        ):
            return result[1]
        return None

    def _async_check_topology(self, data: dict[str, Any]) -> None:
        """Reload the entry when disks, volumes or network interfaces change."""
        system_info = data.get("system_info") or {}
        disks = system_info.get("disks") or []
        volumes = system_info.get("volumes") or []
        network = data.get("network")
        if isinstance(network, dict):
            network_keys = tuple(sorted(str(key) for key in network))
        elif self._topology is not None:
            # Keep the previous interfaces when the optional endpoint fails so
            # a transient error does not reload the entry twice.
            network_keys = self._topology[2]
        else:
            network_keys = ()

        topology = (
            tuple(
                sorted(
                    str(disk_key(disk, idx))
                    for idx, disk in enumerate(disks)
                    if isinstance(disk, dict)
                )
            ),
            tuple(
                sorted(
                    str(volume_key(volume, idx))
                    for idx, volume in enumerate(volumes)
                    if isinstance(volume, dict)
                )
            ),
            network_keys,
        )

        if self._topology is None:
            self._topology = topology
            return
        if topology == self._topology:
            self._pending_topology = None
            return
        if self._pending_topology != topology:
            # First poll with a new topology: wait for a second consecutive
            # confirmation before reloading, so a transient flap does not
            # restart the entry.
            self._pending_topology = topology
            return

        self._topology = topology
        self._pending_topology = None
        if getattr(self.hass, "is_stopping", False):
            return
        self.hass.config_entries.async_schedule_reload(self._entry.entry_id)

    async def async_close(self) -> None:
        """Close the NAS session."""
        await self.client.async_close()
