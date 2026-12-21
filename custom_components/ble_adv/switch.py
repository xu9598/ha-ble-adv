"""Switch Handling."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .codecs.const import ATTR_ON
from .codecs.models import BleAdvEntAttr
from .device import ATTR_IS_ON, BleAdvDevice, BleAdvEntity, BleAdvStateAttribute


class BleAdvBathToggleSwitch(BleAdvEntity, SwitchEntity):
    """Bath-heater toggle switch (ON and OFF share one CMD byte).

    light index: 1=取暖(0x8C), 2=吹风(0x1D), 3=换气(0x1B), 4=负离子(0x43),
    5=摆风(0x18), 6=夜灯(0x08), 7=干燥(0x1A), 8=安心沐浴(0x0D).
    Every press must transmit regardless of the current HA state (toggle
    semantics). All nine features now have a status bit to sync back from the
    status advert (see TRANS_BATH_STATUS): 取暖/吹风/换气/干燥 in dec[12],
    夜灯 in dec[11], 负离子 in dec[15] bit6, 摆风 in dec[15] bit4, 安心沐浴
    in dec[12] bit6. 安心沐浴 controls a device-side timed sequence; the old
    HA automation can be disabled once this switch is verified on-device.
    """

    _attr_device_class = SwitchDeviceClass.SWITCH
    _state_attributes = frozenset([BleAdvStateAttribute(ATTR_IS_ON, False, [ATTR_ON])])

    def __init__(self, device: BleAdvDevice, index: int, translation_key: str) -> None:
        # base_type stays "light" so it matches LightCmd(index) in the code
        # table and the read-only status translators; only the HA platform is switch.
        super().__init__("light", "switch", device, index)
        self._attr_translation_key = translation_key

    async def async_turn_on(self, **_: Any) -> None:  # noqa: ANN401
        await self._toggle_always(True)

    async def async_turn_off(self, **_: Any) -> None:  # noqa: ANN401
        await self._toggle_always(False)

    async def _toggle_always(self, target: bool) -> None:
        self._attr_is_on = target
        try:
            self.async_write_ha_state()
        except Exception:  # noqa: BLE001 - UI update must not block transmit
            pass
        try:
            await self._device.apply_change(
                BleAdvEntAttr([ATTR_ON], {ATTR_ON: target}, self._base_type, self._index)
            )
        except Exception:  # noqa: BLE001 - a TX failure must not break the entity
            self.logger.exception("Failed to advertise bath-heater toggle")


async def async_setup_entry(_: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Entry setup."""
    device: BleAdvDevice = entry.runtime_data
    entities: list[SwitchEntity] = []
    # Midea bath heater toggle switches (ON/OFF share one CMD, every press
    # transmits): 取暖(1,0x8C), 吹风(2,0x1D), 换气(3,0x1B), 负离子(4,0x43),
    # 摆风(5,0x18), 夜灯(6,0x08), 干燥(7,0x1A), 安心沐浴(8,0x0D). Codes
    # confirmed by real captures 2026-12-17/18; 安心沐浴 0x0D confirmed by user
    # 2026-12-19. All nine sync back from status bits (0x20/0x04/0x02/dec11/
    # dec15-bit6/dec15-bit4/dec12-bit0/dec12-bit6).
    if str(getattr(device, "codec_id", "")).startswith("midea_bath"):
        entities.append(BleAdvBathToggleSwitch(device, 1, "bath_heater"))  # 取暖
        entities.append(BleAdvBathToggleSwitch(device, 2, "bath_blow"))  # 吹风
        entities.append(BleAdvBathToggleSwitch(device, 3, "bath_vent"))  # 换气
        entities.append(BleAdvBathToggleSwitch(device, 4, "bath_anion"))  # 负离子
        entities.append(BleAdvBathToggleSwitch(device, 5, "bath_swing"))  # 摆风
        entities.append(BleAdvBathToggleSwitch(device, 6, "bath_nightlight"))  # 夜灯
        entities.append(BleAdvBathToggleSwitch(device, 7, "bath_dry"))  # 干燥
        entities.append(BleAdvBathToggleSwitch(device, 8, "bath_bath"))  # 安心沐浴
    async_add_entities(entities, True)
