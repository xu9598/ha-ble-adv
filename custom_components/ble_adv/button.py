"""Button platform: momentary 升档/降档 buttons for the Midea bath heater.

The bath heater changes the blower / ventilation level with RELATIVE increment
codes (verified by real captures 2026-12-19):
    升档 (level up)   = 0x88
    降档 (level down) = 0x81
Both codes are shared by the blower and ventilation functions and adjust
whichever one is currently active on the unit. The decoded control frame
carries only the command byte (no target-level argument), so these must be
one-shot buttons rather than a numeric "select the exact level" entity.

A press simply calls device.apply_change() with a BUTTON_TYPE attribute whose
ATTR_CMD carries the action; the matching translator (TRANS_BATH) turns it
into the 0x88 / 0x81 advert. These translators are reverse-only disabled, so
the buttons have no on/off state and never interfere with status read-back.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .codecs.const import ATTR_CMD, ATTR_CMD_LEVEL_DOWN, ATTR_CMD_LEVEL_UP, BUTTON_TYPE
from .codecs.models import BleAdvEntAttr
from .device import BleAdvDevice, BleAdvEntity


class BleAdvBathLevelButton(BleAdvEntity, ButtonEntity):
    """Momentary level button. Each press transmits one relative level code.

    index 0 = 升档 (0x88), index 1 = 降档 (0x81).
    """

    def __init__(self, device: BleAdvDevice, index: int, action: str, translation_key: str) -> None:
        super().__init__(BUTTON_TYPE, None, device, index)
        self._attr_translation_key = translation_key
        self._action = action
        # A button has no on/off state. Keep is_on falsy; its id is button_*
        # so incoming status attributes never target it.
        self._attr_is_on = False

    async def async_press(self, **_: Any) -> None:  # noqa: ANN401
        """Press: advertise the relative level code once (every press transmits)."""
        try:
            await self._device.apply_change(
                BleAdvEntAttr([ATTR_CMD], {ATTR_CMD: self._action}, self._base_type, self._index)
            )
        except Exception:  # noqa: BLE001 - a TX failure must not break the entity
            self.logger.exception("Failed to advertise bath-heater level button")


async def async_setup_entry(_: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Set up bath-heater level buttons."""
    device: BleAdvDevice = entry.runtime_data
    entities: list[ButtonEntity] = []
    if str(getattr(device, "codec_id", "")).startswith("midea_bath"):
        entities.append(BleAdvBathLevelButton(device, 0, ATTR_CMD_LEVEL_UP, "bath_level_up"))  # 升档 0x88
        entities.append(BleAdvBathLevelButton(device, 1, ATTR_CMD_LEVEL_DOWN, "bath_level_down"))  # 降档 0x81
    async_add_entities(entities, True)
