"""Home Assistant diagnostics for WebSocket observation and live updates."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Export aggregate counters and sanitized discovery observations, never config entry data or raw messages."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is None:
        return {"websocket": None}
    report = {"websocket": coordinator.ws_observer.report()}
    status = getattr(coordinator, "data", None)
    if status is not None and status.saig2:
        report["sai_discovery"] = coordinator.client.trace.report()
    return report
