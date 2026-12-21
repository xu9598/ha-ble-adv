"""Sensor platform: numeric read-back values from the Midea bath heater.

Three read-only sensors are fed by the plaintext status advert (A8 06 81 50):
  - 取暖温度  : decoded[13], decimal degrees C (30..42, 0xFF when heater off)
  - 吹风档位  : decoded[16], level 1..5
  - 换气档位  : decoded[17], level 1..5

The status codec (MideaBathStatusCodec) places these in BleAdvEncCmd.arg8/arg9/
arg10. Reverse-only translators (TRANS_BATH_STATUS) copy them into
STATUS_TYPE entities with index 9 / 10 / 11 via Trans.copy(), so
device.async_on_command() calls apply_attrs() on these entities. They never
transmit.

The blower countdown (dec[14] -> arg11) was removed as a sensor in 1.0.12:
the status broadcast is sparse and the counter was too inaccurate to be useful.
The status decoder still reads arg11; it simply has no entity to display it.

The heater broadcasts 0xFF in dec[13] while it is off, but the unit keeps the
last set temperature and restores it on next power-on. To match that behavior
the temperature sensor holds its last valid reading instead of showing
'unknown' when the 0xFF sentinel arrives (hold_last=True).
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .codecs.const import (
    ATTR_FAN_LEVEL,
    ATTR_TEMPERATURE,
    ATTR_VENT_LEVEL,
    STATUS_TYPE,
)
from .device import BleAdvDevice, BleAdvEntity, BleAdvEntAttr


class BleAdvValueSensor(BleAdvEntity, SensorEntity):
    """Read-only numeric sensor driven by a reverse-only copy translator."""

    def __init__(
        self,
        device: BleAdvDevice,
        index: int,
        translation_key: str,
        value_attr: str,
        lo: int,
        hi: int,
        device_class: SensorDeviceClass | None = None,
        unit: str | None = None,
        hold_last: bool = False,
    ) -> None:
        super().__init__(STATUS_TYPE, None, device, index)
        self._attr_translation_key = translation_key
        self._value_attr = value_attr
        self._lo = lo
        self._hi = hi
        # hold_last: when an out-of-range sentinel arrives (0xFF temperature
        # while heater is off), keep the previous valid reading instead of
        # reporting None/'unknown'. Mirrors the unit remembering its last set
        # temperature across power cycles.
        self._hold_last = hold_last
        # BleAdvEntity.is_on gates updates in device.async_on_command(); a
        # read-only sensor has no real on/off, so keep it truthy to always
        # accept incoming status values.
        self._attr_is_on = True
        self._attr_native_value: int | None = None
        self._attr_available = device.available
        if device_class is not None:
            self._attr_device_class = device_class
        if unit is not None:
            self._attr_native_unit_of_measurement = unit
        self._attr_state_class = SensorStateClass.MEASUREMENT

    def apply_attrs(self, ent_attr: BleAdvEntAttr) -> None:
        """Update native_value from the copied numeric arg, guarding validity."""
        if self._value_attr in ent_attr.chg_attrs:
            raw = ent_attr.attrs.get(self._value_attr)
            try:
                val = int(raw)
            except (TypeError, ValueError):
                val = -1
            if self._lo <= val <= self._hi:
                self._attr_native_value = val
            elif not self._hold_last:
                # Out-of-range level -> None -> HA shows 'unknown'.
                self._attr_native_value = None
            # hold_last sensors (temperature): ignore the 0xFF sentinel and
            # keep the last valid reading, so turning the heater off does not
            # blank the displayed set temperature.

    @property
    def native_value(self) -> int | None:
        """Return the current numeric value."""
        return self._attr_native_value


async def async_setup_entry(_: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Set up bath-heater numeric sensors."""
    device: BleAdvDevice = entry.runtime_data
    entities: list[SensorEntity] = []
    if str(getattr(device, "codec_id", "")).startswith("midea_bath"):
        entities.append(
            BleAdvValueSensor(
                device,
                9,
                "bath_temperature",
                ATTR_TEMPERATURE,
                16,
                60,
                SensorDeviceClass.TEMPERATURE,
                UnitOfTemperature.CELSIUS,
                hold_last=True,  # keep last set temp when heater sends 0xFF
            )
        )
        entities.append(
            BleAdvValueSensor(
                device,
                10,
                "bath_fan_level",
                ATTR_FAN_LEVEL,
                1,
                5,
            )
        )
        entities.append(
            BleAdvValueSensor(
                device,
                11,
                "bath_vent_level",
                ATTR_VENT_LEVEL,
                1,
                5,
            )
        )
    async_add_entities(entities, True)
