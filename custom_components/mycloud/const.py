"""Constants for the WD My Cloud integration."""

from __future__ import annotations

DOMAIN = "mycloud"

CONF_HOST = "Host"
CONF_USERNAME = "Username"
CONF_PASSWORD = "Password"  # noqa: S105
CONF_SERIAL = "Serial"
CONF_HTTPS = "https"
CONF_UPDATE_INTERVAL = "update_interval"

# Legacy key. It is only read to reject entries created for OS2, which this
# integration no longer supports. New entries are always OS5.
CONF_VERSION = "Version"

DEFAULT_UPDATE_INTERVAL = 600
MIN_UPDATE_INTERVAL = 30
MAX_UPDATE_INTERVAL = 86400

# The upstream wdnas-client library uses a plain aiohttp request without an
# explicit timeout. Keep every request bounded so a dead NAS cannot block the
# Home Assistant event loop forever.
REQUEST_TIMEOUT = 30

# The parallel requests take at most ~REQUEST_TIMEOUT; the margin covers a
# slow NAS and scheduling overhead for one whole poll.
FETCH_TIMEOUT = 90

# OS5 accepts one admin session at a time. When another session is active,
# wait before retrying instead of asking for the password or hammering the NAS.
ADMIN_SESSION_BUSY_RETRY = 300

# The firmware blocks an account or an IP after repeated failed logins. WD
# documents a 1-2 hour IP block; retry later and never keep submitting the
# password while the block is active.
ACCOUNT_LOCKED_RETRY = 1800
