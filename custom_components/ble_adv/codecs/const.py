"""Const def."""

DEVICE_TYPE = "device"

# Read-only status sensor type (e.g. bath heater ventilation / blower state).
# Uses its own base type so async_on_command routes ent_attrs to the dedicated
# binary_sensor entities instead of the device-command branch.
STATUS_TYPE = "status"

# Momentary level buttons (升档/降档). Uses its own base type so a press is a
# one-shot transmit with no on/off state and no status read-back.
BUTTON_TYPE = "button"

# Commands carried on BUTTON_TYPE entities to select which level code to send.
ATTR_CMD_LEVEL_UP = "level_up"
ATTR_CMD_LEVEL_DOWN = "level_down"

FAN_TYPE = "fan"

LIGHT_TYPE = "light"
LIGHT_TYPE_ONOFF = "onoff"
LIGHT_TYPE_RGB = "rgb"
LIGHT_TYPE_CWW = "cww"

ATTR_ON = "on"
ATTR_CMD = "cmd"
ATTR_CMD_BR_UP = "B+"
ATTR_CMD_BR_DOWN = "B-"
ATTR_CMD_CT_UP = "K-"  # Warmer
ATTR_CMD_CT_DOWN = "K+"  # Colder
ATTR_CMD_PAIR = "pair"
ATTR_CMD_TIMER = "timer"
ATTR_CMD_TOGGLE = "toggle"
ATTR_CMD_UNPAIR = "unpair"
ATTR_TIME = "s"
ATTR_STEP = "step"
ATTR_SUB_TYPE = "sub_type"

ATTR_BR = "br"
ATTR_CT = "ct"  # CT 0.0 => COLD, CT 1.0 => WARM
ATTR_CT_REV = "ctr"  # CTR 0.0 => WARM, CTR 1.0 => COLD
ATTR_COLD = "cold"
ATTR_WARM = "warm"
ATTR_RED = "r"
ATTR_GREEN = "g"
ATTR_BLUE = "b"
ATTR_RED_F = "rf"
ATTR_GREEN_F = "gf"
ATTR_BLUE_F = "bf"
ATTR_EFFECT = "effect"
ATTR_EFFECT_NM = "nm"
ATTR_EFFECT_RGB = "rgb"
ATTR_EFFECT_RGBK = "rgbk"

ATTR_SPEED = "speed"
ATTR_SPEED_COUNT = "speed_count"
ATTR_DIR = "dir"
ATTR_OSC = "osc"
ATTR_PRESET = "preset"
ATTR_PRESET_BREEZE = "breeze"
ATTR_PRESET_SLEEP = "sleep"

# Numeric read-back sensor attributes (bath heater). Carried on a status entity
# via Trans.copy(); native_value is updated from the decoded status advert.
ATTR_TEMPERATURE = "temperature"  # 取暖设定温度 (℃, 30..42; 0xFF = off)
ATTR_FAN_LEVEL = "fan_level"  # 吹风档位 (dec[16], 1..5)
ATTR_VENT_LEVEL = "vent_level"  # 换气档位 (dec[17], 1..5)
