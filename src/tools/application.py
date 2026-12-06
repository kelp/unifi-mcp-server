"""Application information tools."""

from typing import Any

from ..api.client import UniFiClient
from ..config import APIType, Settings
from ..utils import get_logger, validate_site_id
from ..utils.tool_kind import read_tool

logger = get_logger(__name__)


@read_tool
async def get_application_info(settings: Settings) -> dict:
    """Get UniFi Network application information.

    Args:
        settings: Application settings

    Returns:
        Application information dictionary

    Example:
        >>> info = await get_application_info(settings)
        >>> print(info["application_version"])
    """
    async with UniFiClient(settings) as client:
        logger.info("Fetching application information")

        # Authenticate if not already done
        if not client.is_authenticated:
            await client.authenticate()

        # The documented resource is the Integration API's "info" route;
        # its concrete path varies by API mode (get_integration_path adds
        # the /v1, /integration/v1 or /proxy/network/integration/v1
        # prefix). The previous "application/info" resource does not exist
        # and 404s on every controller. The documented response carries a
        # single key, applicationVersion — the version/build/deploymentType/
        # capabilities/systemInfo keys this tool used to report came from
        # nowhere real and were always None.
        response = await client.get(settings.get_integration_path("info"))

        # Extract data from response
        if isinstance(response, list):
            data = response[0] if response else {}
        else:
            _raw = response.get("data", response)
            data = _raw[0] if isinstance(_raw, list) else _raw

        # Report the documented key under this server's snake_case convention
        # and pass anything else through verbatim, so a future controller that
        # says more is not silenced by an allowlist.
        return {
            "application_version": data.get("applicationVersion"),
            **{k: v for k, v in data.items() if k != "applicationVersion"},
        }


# Section key -> fields to report. This is an allowlist: the settings
# sections also hold secrets (SSH password hashes, private keys, tokens),
# and a field that is not named here never leaves the server.
_SECURITY_SETTING_FIELDS: dict[str, tuple[str, ...]] = {
    "usg": (
        "upnp_enabled",
        "upnp_nat_pmp_enabled",
        "upnp_secure_mode",
        "upnp_wan_interface",
        "syn_cookies",
        "send_redirects",
        "receive_redirects",
        "broadcast_ping",
    ),
    "doh": ("state", "server_names"),
    "ips": ("ips_mode", "dns_filtering", "ad_blocking_enabled"),
    "teleport": ("enabled",),
    "magic_site_to_site_vpn": ("enabled",),
    "snmp": ("enabled", "enabledV3"),
    "ssl_inspection": ("state",),
    "rsyslogd": ("enabled", "this_controller", "this_controller_encrypted_only"),
    "super_mgmt": ("discoverable", "autobackup_enabled"),
    "mgmt": (
        "auto_upgrade",
        "advanced_feature_enabled",
        "debug_tools_enabled",
        "unifi_idp_enabled",
    ),
}


@read_tool
async def get_security_settings(site_id: str, settings: Settings) -> dict[str, Any]:
    """Get the site settings that matter for a security review.

    Reads the legacy ``get/setting`` sections and reports UPnP, encrypted
    DNS (DoH), IPS mode, device SSH, Teleport, Site Magic VPN, SNMP, SSL
    inspection, remote syslog and auto-upgrade. Secrets in those sections
    (SSH password hashes, keys, tokens) are never returned. Device SSH is
    reported as ``enabled``, ``password_auth_enabled`` and ``key_count``.

    Only available with the local gateway API (api_type="local").

    Args:
        site_id: Site identifier
        settings: Application settings

    Returns:
        One dictionary per settings section, keyed by section name
    """
    site_id = validate_site_id(site_id)
    if settings.api_type != APIType.LOCAL:
        raise NotImplementedError("get_security_settings requires UNIFI_API_TYPE='local'.")

    async with UniFiClient(settings) as client:
        logger.info("Fetching security settings")
        if not client.is_authenticated:
            await client.authenticate()
        response = await client.get(f"/ea/sites/{site_id}/get/setting")

    items = response if isinstance(response, list) else response.get("data", [])
    sections = {i.get("key"): i for i in items if isinstance(i, dict)}

    result: dict[str, Any] = {}
    for key, fields in _SECURITY_SETTING_FIELDS.items():
        section = sections.get(key)
        if section is not None:
            result[key] = {f: section[f] for f in fields if f in section}

    mgmt = sections.get("mgmt")
    if mgmt is not None:
        result["device_ssh"] = {
            "enabled": mgmt.get("x_ssh_enabled"),
            "password_auth_enabled": mgmt.get("x_ssh_auth_password_enabled"),
            "key_count": len(mgmt.get("x_ssh_keys") or []),
        }
    return result
