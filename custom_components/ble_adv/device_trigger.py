"""Provides device triggers."""

from abc import abstractmethod
from typing import Any, cast

import voluptuous as vol
from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import state as state_trigger
from homeassistant.const import (
    CONF_DEVICE,
    CONF_DEVICE_ID,
    CONF_DOMAIN,
    CONF_PLATFORM,
    CONF_STATE,
    CONF_TYPE,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers.singleton import singleton
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, TRIGGER_TYPE_ANY_STATE
from .device import BleAdvDevice
from .helpers import get_device_from_id


class _SubTriggerBase:
    def __init__(self, conf_type: str, schema: dict[Any, Any]) -> None:
        self.conf_type: str = conf_type
        self.base_schema = vol.Schema(schema)
        self.full_schema = DEVICE_TRIGGER_BASE_SCHEMA.extend({vol.Required(CONF_TYPE): conf_type, **schema})

    @abstractmethod
    async def attach_trigger(self, hass: HomeAssistant, config: ConfigType, action: TriggerActionType, trigger_info: TriggerInfo) -> CALLBACK_TYPE:
        """Attach a trigger."""


class _AnyStateTrigger(_SubTriggerBase):
    PARAMS = {state_trigger.CONF_FROM: None, state_trigger.CONF_TO: None}
    SCHEMA = {(vol.Required(x) if v is not None else vol.Optional(x)): vol.Any(str, [str], None) for x, v in PARAMS.items()}

    def __init__(self) -> None:
        super().__init__(TRIGGER_TYPE_ANY_STATE, _AnyStateTrigger.SCHEMA)

    async def attach_trigger(self, hass: HomeAssistant, config: ConfigType, action: TriggerActionType, trigger_info: TriggerInfo) -> CALLBACK_TYPE:
        """Attach a trigger."""
        device: BleAdvDevice = await get_device_from_id(hass, config[CONF_DEVICE_ID])
        state_config = {
            CONF_PLATFORM: CONF_STATE,
            state_trigger.CONF_ENTITY_ID: device.entity_ids,
            state_trigger.CONF_FROM: config.get(state_trigger.CONF_FROM),
            state_trigger.CONF_TO: config.get(state_trigger.CONF_TO),
        }
        state_config = await state_trigger.async_validate_trigger_config(hass, state_config)
        return await state_trigger.async_attach_trigger(hass, state_config, action, trigger_info, platform_type=CONF_DEVICE)


@singleton(f"{DOMAIN}/device_triggers")
def _get_triggers(_: HomeAssistant) -> dict[str, _SubTriggerBase]:
    triggers = [_AnyStateTrigger()]
    return {tr.conf_type: tr for tr in triggers}


def _get_trigger(hass: HomeAssistant, conf_type: str) -> _SubTriggerBase:
    if (sub_trig := _get_triggers(hass).get(conf_type)) is not None:
        return sub_trig
    msg = f"Unsupported trigger type '{conf_type}'"
    raise vol.Invalid(msg)


async def async_validate_trigger_config(hass: HomeAssistant, config: ConfigType) -> ConfigType:
    """Validate trigger config dynamically based on CONF_TYPE."""
    return cast("ConfigType", _get_trigger(hass, config[CONF_TYPE]).full_schema(config))


async def async_attach_trigger(hass: HomeAssistant, config: ConfigType, action: TriggerActionType, trigger_info: TriggerInfo) -> CALLBACK_TYPE:
    """Attach a trigger."""
    return await _get_trigger(hass, config[CONF_TYPE]).attach_trigger(hass, config, action, trigger_info)


async def async_get_triggers(hass: HomeAssistant, device_id: str) -> list[dict[str, str]]:
    """List device triggers."""
    return [{CONF_PLATFORM: CONF_DEVICE, CONF_DOMAIN: DOMAIN, CONF_DEVICE_ID: device_id, CONF_TYPE: x} for x in _get_triggers(hass)]


async def async_get_trigger_capabilities(hass: HomeAssistant, config: ConfigType) -> dict[str, Any]:
    """List trigger capabilities."""
    return {"extra_fields": _get_trigger(hass, config[CONF_TYPE]).base_schema}
