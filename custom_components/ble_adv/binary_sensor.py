"""Binary sensor platform: device online/offline (connectivity)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval

from .codecs.const import ATTR_ON, STATUS_TYPE
from .const import CONF_ONLINE_TIMEOUT
from .device import ATTR_IS_ON, BleAdvDevice, BleAdvDeviceEntity, BleAdvEntity, BleAdvStateAttribute


class BleAdvOnlineSensor(BleAdvDeviceEntity, BinarySensorEntity):
    """Connectivity sensor: on when a matching advert was heard recently.

    The device's `last_seen` is refreshed by the coordinator whenever a status
    or command advert matching this device arrives. When no advert is received
    for CONF_ONLINE_TIMEOUT seconds the sensor turns off (device offline /
    out of range / powered down). This is a receive-side health indicator and
    is independent of `available` (which tracks whether a TX adapter exists).
    """

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, device: BleAdvDevice) -> None:
        # unique_id = <device>_online ; translation_key = "online"
        super().__init__("online", device)
        self._unsub_timer: Any | None = None

    @property
    def is_on(self) -> bool:
        """Return True if the device was heard from within the timeout window."""
        return self._device.is_online

    async def async_added_to_hass(self) -> None:
        """Start periodic refresh so the sensor flips to off on advert timeout."""
        await super().async_added_to_hass()
        # Poll at a quarter of the timeout (min 2s) - enough resolution to
        # detect 'offline' without needing a push from the receive path.
        self._unsub_timer = async_track_time_interval(
            self.hass,
            self._async_refresh,
            timedelta(seconds=max(2, CONF_ONLINE_TIMEOUT // 4)),
        )

    async def async_will_remove_from_hass(self) -> None:
        """Cancel the refresh timer on unload."""
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        await super().async_will_remove_from_hass()

    async def _async_refresh(self, _: Any) -> None:
        """Re-evaluate online state and publish changes."""
        self.async_write_ha_state()


class BleAdvStatusSensor(BleAdvEntity, BinarySensorEntity):
    """Read-only status sensor fed by the bath heater plaintext status advert.

    Uses base_type STATUS_TYPE with a distinct index per feature so the
    reverse-only status translators (see midea.py TRANS_BATH_STATUS) can drive
    its on/off state via apply_attrs(). It never transmits: no turn_on/off
    override is provided, and its translators are all no_direct().
    """

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _state_attributes = frozenset([BleAdvStateAttribute(ATTR_IS_ON, False, [ATTR_ON])])

    def __init__(self, device: BleAdvDevice, index: int, translation_key: str) -> None:
        super().__init__(STATUS_TYPE, None, device, index)
        self._attr_translation_key = translation_key


async def async_setup_entry(_: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Entry setup."""
    device: BleAdvDevice = entry.runtime_data
    entities: list[BinarySensorEntity] = [BleAdvOnlineSensor(device)]
    # Midea bath heater: read-only status sensors for ventilation / blower /
    # light / heater / night light / drying / ionizer. They follow the real
    # device state from status adverts; not controllable. index 3 = 取暖 reads
    # bit 0x20 only, independent of the 30s protective blower (bit 0x04) after
    # heater-off. index 4 = 夜灯 reads its own byte dec[11] (not in the feature
    # mask). index 5 = 干燥 reads dec[12] bit0 (0x01), verified stable 1.0.1.
    # index 6 = 负离子 reads dec[15] bit6 (0x40), verified stable 1.0.2.
    # index 7 = 摆风 reads dec[15] bit4 (0x10), verified 2026-12-19 (1.0.3):
    # dec[15] is a composite byte, bit6=负离子 / bit4=摆风, independent of each
    # other. index 8 = 安心沐浴 reads dec[12] bit6 (0x40), test build 1.0.4:
    # bit6 never appeared in 345 historical frames; seen once when user turned
    # 安心沐浴 on then immediately off. Pending on-device hold verification.
    if str(getattr(device, "codec_id", "")).startswith("midea_bath"):
        entities.append(BleAdvStatusSensor(device, 0, "bath_vent"))  # 换气
        entities.append(BleAdvStatusSensor(device, 1, "bath_blow"))  # 吹风
        entities.append(BleAdvStatusSensor(device, 2, "bath_light"))  # 照明
        entities.append(BleAdvStatusSensor(device, 3, "bath_heater"))  # 取暖
        entities.append(BleAdvStatusSensor(device, 4, "bath_nightlight"))  # 夜灯
        entities.append(BleAdvStatusSensor(device, 5, "bath_dry"))  # 干燥
        entities.append(BleAdvStatusSensor(device, 6, "bath_anion"))  # 负离子
        entities.append(BleAdvStatusSensor(device, 7, "bath_swing"))  # 摆风
        entities.append(BleAdvStatusSensor(device, 8, "bath_bath"))  # 安心沐浴
    async_add_entities(entities, True)
