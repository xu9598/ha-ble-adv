"""Midea (美的照明 mini-program) BLE codec for ha-ble-adv.

Protocol reverse-engineered from the hassbian forum posts by xhack123
(fan lamp, 11 4D 19 header) AND from real captures of the 暖浴舱 001 bath
heater (A8 06 81 0F header) on 2026-12-15.

Fan lamp control frame (forum):
    02 01 02 1B FF 11 4D 19 FLAG MAC(6) CH DATA(15)
    idx = FLAG & 0x0F ; cmd at plain[2]

Bath heater control frame (暖浴舱 001, captured):
    02 01 02 1B FF A8 06 81 0F FLAG MAC(6) DATA(15)
    idx = FLAG >> 4 (low nibble fixed 0x9) ; cmd at plain[3]
    checksum = sum(plain[:14]) & 0xFF
"""

from __future__ import annotations

from random import randint
from typing import ClassVar

from .const import (
    ATTR_CMD,
    ATTR_CMD_LEVEL_DOWN,
    ATTR_CMD_LEVEL_UP,
    ATTR_FAN_LEVEL,
    ATTR_VENT_LEVEL,
    ATTR_TEMPERATURE,
    ATTR_TIME,
    ATTR_ON,
)
from .models import (
    BleAdvCodec,
    BleAdvConfig,
    BleAdvEncCmd,
    ButtonCmd,
    DeviceCmd,
    LightCmd,
    FanCmd,
    StatusCmd,
    Trans,
)
from .models import EncoderMatcher as EncCmd


def _build_table(mac_le: bytes) -> list[int]:
    """Derive the 16-byte XOR table from MAC (little endian)."""
    table: list[int] = []
    left, right = 0, 1
    while left < 5:
        table.append((mac_le[left] + mac_le[right]) & 0xFF)
        right += 1
        if right == 6:
            left += 1
            right = left + 1
    table.append(sum(mac_le) & 0xFF)
    return table


class MideaCodec(BleAdvCodec):
    """Codec for Midea fan lamp (forum 11 4D 19 protocol)."""

    HEADER: ClassVar[bytes] = bytes([0x11, 0x4D, 0x19])
    CH: ClassVar[int] = 0x01
    VERSION: ClassVar[int] = 0x01

    _len = 23  # FLAG(1) + MAC(6) + CH(1) + DATA(15)

    def decrypt(self, buffer: bytearray) -> bytearray | None:
        if len(buffer) < self._len:
            return None
        flag = buffer[0]
        idx = flag & 0x0F
        mac_le = bytes(buffer[1:7])
        enc = buffer[8:23]
        table = _build_table(mac_le)
        dec = bytearray(enc[j] ^ table[(idx + j) % 16] for j in range(len(enc)))
        return mac_le + dec

    def encrypt(self, decoded: bytearray) -> bytearray:
        mac_le = bytes(decoded[:6])
        plain = bytes(decoded[6:21])
        table = _build_table(mac_le)
        idx = randint(0, 15)
        enc = bytearray(plain[j] ^ table[(idx + j) % 16] for j in range(len(plain)))
        flag = (0x01 << 4) | idx
        return bytearray([flag]) + mac_le + bytearray([self.CH]) + enc

    def convert_to_enc(self, decoded: bytearray) -> tuple[BleAdvEncCmd | None, BleAdvConfig | None]:
        mac_le = bytes(decoded[:6])
        plain = decoded[6:21]
        conf = BleAdvConfig()
        conf.id = int.from_bytes(mac_le, "little")
        cmd = plain[2] if len(plain) > 2 else 0
        param = plain[3] if len(plain) > 3 else 0
        arg0 = plain[4] if len(plain) > 4 else 0
        arg1 = plain[5] if len(plain) > 5 else 0
        arg2 = plain[6] if len(plain) > 6 else 0
        return BleAdvEncCmd(cmd, param, arg0, arg1, arg2), conf

    def convert_from_enc(self, enc_cmd: BleAdvEncCmd, conf: BleAdvConfig) -> bytearray:
        mac_le = conf.id.to_bytes(6, "little")
        values = [enc_cmd.cmd, enc_cmd.param, enc_cmd.arg0, enc_cmd.arg1, enc_cmd.arg2]
        while len(values) > 1 and values[-1] == 0:
            values.pop()
        cmd_type = 0x01 if len(values) > 1 else 0x00
        checksum = (self.CH + self.VERSION + cmd_type + sum(values)) & 0xFF
        plain = [self.VERSION, cmd_type] + values
        while len(plain) < 15:
            plain.append(0x00)
        plain.append(checksum)
        return bytearray(mac_le) + bytearray(plain[:15])

    def convert_multi_from_enc(self, enc_cmd: BleAdvEncCmd, conf: BleAdvConfig) -> list[bytearray]:
        buffers = [self.convert_from_enc(enc_cmd, conf)]
        end_cmd = BleAdvEncCmd(0x00)
        buffers.append(self.convert_from_enc(end_cmd, conf))
        return buffers


class MideaBathCodec(BleAdvCodec):
    """Codec for Midea 暖浴舱 001 bath heater (A8 06 81 0F protocol).

    Verified against real按键 capture 2026-12-15:
      header  = A8 06 81 0F
      flag    = (idx << 4) | 0x09, idx in 0..15 (rolling key index)
      plain   = [01, 01, 00, CMD, 00*10, CHECKSUM]  (15 bytes)
      checksum= sum(plain[:14]) & 0xFF
      every command is sent as CMD frame then END (cmd=00) frame.
    """

    HEADER: ClassVar[bytes] = bytes([0xA8, 0x06, 0x81, 0x0F])
    VERSION: ClassVar[int] = 0x01

    _len = 22  # FLAG(1) + MAC(6) + DATA(15)  (no separate CH byte)
    # Each command is CMD+END (2 frames). Repeating EACH frame (force_repeat)
    # widens the RX window so the periodic-scanner bath heater reliably catches it.
    force_repeat: bool = True
    # TX timing is pinned at the codec level so it applies even to entries saved
    # before this fix (coordinator uses codec.tx_* over the stored device values).
    #
    # The bath heater scans at a very low duty cycle (awake only tens of ms per
    # ~1s). Two things matter for reliable capture:
    #   1) DENSE advertising: the HCI adv interval should be SHORT so that during
    #      the device's brief awake window at least one packet is on air. The
    #      effective adv period = max(0x20, int(interval*1.6)) * 0.625ms, so
    #      interval=30 -> ~30ms period. interval=100 would give a ~100ms period,
    #      3x sparser, and often miss the short awake window entirely.
    #   2) LONG total span: total advertise time = 0.0009*repeat*interval*frames.
    #      Widen this by raising REPEAT (not interval) to ~1.6s so several scan
    #      windows are covered without sacrificing packet density.
    # interval=30 + repeat=30 -> ~1.62s span with ~30ms-dense packets.
    tx_interval: int = 30
    tx_repeat: int = 30

    def decrypt(self, buffer: bytearray) -> bytearray | None:
        if len(buffer) < self._len:
            return None
        flag = buffer[0]
        idx = flag >> 4
        mac_le = bytes(buffer[1:7])
        enc = buffer[7:22]
        table = _build_table(mac_le)
        dec = bytearray(enc[j] ^ table[(idx + j) % 16] for j in range(len(enc)))
        return mac_le + dec

    def encrypt(self, decoded: bytearray) -> bytearray:
        mac_le = bytes(decoded[:6])
        plain = bytes(decoded[6:21])
        table = _build_table(mac_le)
        idx = randint(0, 15)
        enc = bytearray(plain[j] ^ table[(idx + j) % 16] for j in range(len(plain)))
        flag = (idx << 4) | 0x09
        return bytearray([flag]) + mac_le + enc

    def convert_to_enc(self, decoded: bytearray) -> tuple[BleAdvEncCmd | None, BleAdvConfig | None]:
        mac_le = bytes(decoded[:6])
        plain = decoded[6:21]
        conf = BleAdvConfig()
        conf.id = int.from_bytes(mac_le, "little")
        cmd = plain[3] if len(plain) > 3 else 0
        return BleAdvEncCmd(cmd), conf

    def convert_from_enc(self, enc_cmd: BleAdvEncCmd, conf: BleAdvConfig) -> bytearray:
        mac_le = conf.id.to_bytes(6, "little")
        cmd = enc_cmd.cmd & 0xFF
        plain = [self.VERSION, 0x01, 0x00, cmd] + [0x00] * 10
        plain.append(sum(plain) & 0xFF)
        return bytearray(mac_le) + bytearray(plain[:15])

    def convert_multi_from_enc(self, enc_cmd: BleAdvEncCmd, conf: BleAdvConfig) -> list[bytearray]:
        buffers = [self.convert_from_enc(enc_cmd, conf)]
        buffers.append(self.convert_from_enc(BleAdvEncCmd(0x00), conf))
        return buffers


class MideaBathStatusCodec(BleAdvCodec):
    """Read-only codec for bath heater STATUS broadcasts (A8 06 81 50 header).

    The bath heater periodically emits a PLAINTEXT status advert (~5s):
        A8 06 81 50 01 MAC(6) F7 00 <light> 64 ... CHECKSUM
    This codec does NOT transmit. Its only job is to decode the light on/off
    state so the HA light entity can follow the real device state (the command
    codec 0x06 is a toggle, so without this the HA state drifts out of sync).

    After header removal the decrypt buffer is 22 bytes, where:
        buf[1:7] = MAC (little endian), buf[9] = light state (0x00 off / 0x01 on).
    Verified from real captures 2026-12-15: off=...00 64...E9, on=...01 64...EA.
    """

    HEADER: ClassVar[bytes] = bytes([0xA8, 0x06, 0x81, 0x50])
    VERSION: ClassVar[int] = 0x01

    _len = 22  # decrypt buffer length (22 bytes after the 4-byte header)

    def decrypt(self, buffer: bytearray) -> bytearray | None:
        # Status advert is plaintext - no XOR unwhitening involved.
        return buffer

    def encrypt(self, decoded: bytearray) -> bytearray:
        # Read-only codec: never used to transmit.
        return decoded

    def convert_to_enc(self, decoded: bytearray) -> tuple[BleAdvEncCmd | None, BleAdvConfig | None]:
        if len(decoded) < 13:
            return None, None
        mac_le = bytes(decoded[1:7])
        conf = BleAdvConfig()
        conf.id = int.from_bytes(mac_le, "little")
        # pair_bath hardcodes device index=1; match() compares config.index,
        # so the decoded status config must use the same index to be accepted.
        conf.index = 1
        # One status advert carries several independent on/off flags. EncoderMatcher
        # requires a fixed cmd, so keep cmd constant and place each flag in its own
        # field, letting separate reverse-only translators update each entity:
        #   param = light       (dec[9],  1=on / 0=off)  -> light_0
        #   arg0  = vent        (dec[12] bit1 0x02)      -> status sensor index 0
        #   arg1  = blower      (dec[12] bit2 0x04)      -> status sensor index 1
        #   arg2  = heater      (dec[12] bit5 0x20)      -> status sensor index 3
        #   arg3  = night light (dec[11], 1=on / 0=off)  -> status sensor index 4
        #   arg4  = drying        (dec[12] bit0 0x01)    -> status sensor index 5
        #   arg5  = ionizer       (dec[15] bit6 0x40)    -> status sensor index 6
        #   arg6  = swing         (dec[15] bit4 0x10)    -> status sensor index 7
        #   arg7  = bath (安心沐浴)(dec[12] bit6 0x40)    -> status sensor index 8
        # Light decoding (dec[9]) is unchanged from the original implementation.
        # Heater is read from bit 0x20 only. The 30s protective blower that runs
        # after heater-off shows up as bit 0x04 (blower); it must NOT contaminate
        # the heater flag, so each bit is decoded strictly independently.
        # Night light has its OWN byte (dec[11]) - verified 2026-12-18 across
        # three night-light captures: dec[11]=0x01 only when night light was
        # pressed, 0x00 in every other capture (heater/dry/ion/沐浴/照明). It is
        # a separate field, not part of the dec[12] feature mask.
        # Drying uses dec[12] bit0 (0x01): across all 333 historical status
        # frames this bit appeared ONLY in the "dry" capture, pulsing 00<->01
        # alongside CMD 0x1A. Verified stable on-device 2026-12-18 (1.0.1).
        # Ionizer uses dec[15] bit6 (0x40): 0x2D (off) -> 0x6D (on). Two captures
        # explicitly labeled "负离子开关" both show bit40=0 before and =1 after
        # pressing CMD 0x43, and a rapid multi-press capture toggles 0->1->0.
        # Verified stable on-device 2026-12-19 (1.0.2); the earlier "bit40
        # also appears in swing captures" was because swing-on raises 0x10,
        # which flips 0x2D->0x3D, NOT bit40. dec[15] is a COMPOSITE byte:
        #   bit6 0x40 = ionizer, bit4 0x10 = swing.
        # Swing uses dec[15] bit4 (0x10): 0x2D (off) -> 0x3D (on). Verified
        # 2026-12-19: pressing CMD 0x18 raised d15 2D->3D, three more toggle
        # presses brought it back to 2D. Blower-on keeps d15=2D (not a blow
        # flag) and 沐浴(CMD 0x0D) adds no bit, so 0x10 is swing-specific.
        # 安心沐浴 uses dec[12] bit6 (0x40): across all 345 historical status
        # frames dec[12] only ever held 00/01/02/04/06/20 - bit6 NEVER appeared.
        # 2026-12-19 capture: pressing 安心沐浴 produced a one-frame status with
        # dec[12]=0x40 (and dec[13]=0x23), then it returned to 00 as the user
        # immediately pressed off. The following dec[14] 1F->19 countdown is the
        # 30s post-bath blower, NOT a bath-mode flag; do not use dec[14] here.
        light_on = 1 if decoded[9] != 0 else 0
        feature = decoded[12]
        vent_on = 1 if (feature & 0x02) else 0
        blow_on = 1 if (feature & 0x04) else 0
        heat_on = 1 if (feature & 0x20) else 0
        night_on = 1 if decoded[11] else 0
        dry_on = 1 if (feature & 0x01) else 0
        dec15 = decoded[15]
        ion_on = 1 if (dec15 & 0x40) else 0
        swing_on = 1 if (dec15 & 0x10) else 0
        bath_on = 1 if (feature & 0x40) else 0
        # Numeric read-back fields (2026-12-19 capture, verified byte-by-byte):
        #   dec[13] = 取暖设定温度, decimal degrees C (30..42); 0xFF when heater off.
        #   dec[16] = 吹风档位 1..5 (05->04->03->02->01 as the user stepped down).
        #   dec[17] = 换气档位 1..5 (05->04->03->02->01 as the user stepped down;
        #             dec[16] stays 05 throughout a vent-level sweep, so the two
        #             level bytes are independent).
        #   dec[14] = 吹风倒计时, a descending counter (~0x16..0x1F) during the
        #             automatic ~30s blower after 沐浴/取暖/干燥. Kept in arg11
        #             for protocol completeness; no sensor entity since 1.0.12.
        temp = decoded[13] if len(decoded) > 13 else 0xFF
        level = decoded[16] if len(decoded) > 16 else 0
        vent_level = decoded[17] if len(decoded) > 17 else 0
        countdown = decoded[14] if len(decoded) > 14 else 0
        return BleAdvEncCmd(0x10, param=light_on, arg0=vent_on, arg1=blow_on, arg2=heat_on, arg3=night_on, arg4=dry_on, arg5=ion_on, arg6=swing_on, arg7=bath_on, arg8=temp, arg9=level, arg10=vent_level, arg11=countdown), conf

    def convert_from_enc(self, enc_cmd: BleAdvEncCmd, conf: BleAdvConfig) -> bytearray:
        # Read-only: status codec never builds a transmit advert.
        return bytearray()


# ---------------------------------------------------------------------------
# Translators
# ---------------------------------------------------------------------------

TRANS_FAN_LAMP = [
    Trans(LightCmd().act(ATTR_ON, True), EncCmd(0x06)).no_reverse(),
    Trans(LightCmd().act(ATTR_ON, False), EncCmd(0x06)).no_reverse(),
    Trans(FanCmd().act(ATTR_ON, True), EncCmd(0x09)).no_reverse(),
    Trans(FanCmd().act(ATTR_ON, False), EncCmd(0x09)).no_reverse(),
    Trans(FanCmd().act(ATTR_CMD, "speed_1"), EncCmd(0x19)).no_direct(),
    Trans(FanCmd().act(ATTR_CMD, "speed_2"), EncCmd(0x1A)).no_direct(),
    Trans(FanCmd().act(ATTR_CMD, "speed_3"), EncCmd(0x81)).no_direct(),
    Trans(FanCmd().act(ATTR_CMD, "speed_4"), EncCmd(0x88)).no_direct(),
    Trans(FanCmd().act(ATTR_CMD, "speed_5"), EncCmd(0x85)).no_direct(),
    Trans(FanCmd().act(ATTR_CMD, "speed_6"), EncCmd(0x86)).no_direct(),
    Trans(DeviceCmd().act(ATTR_CMD, "timer_1h"), EncCmd(0x52)).no_direct(),
    Trans(DeviceCmd().act(ATTR_CMD, "timer_off"), EncCmd(0x50)).no_direct(),
]

# Bath heater STATUS read-back: map decoded status flags -> entity states.
# reverse-only (no_direct) so these NEVER generate a transmit advert; they only
# update HA entities when a plaintext status broadcast is received.
# MideaBathStatusCodec.convert_to_enc keeps cmd=0x10 fixed and carries the
# flags in param (light), arg0 (ventilation), arg1 (blower). Each translator
# matches on its own field so one status advert updates all three entities.
TRANS_BATH_STATUS = [
    # 照明 (light_0 switch): param 1=on / 0=off. Same result as the old 0x10/0x11 map.
    Trans(LightCmd(0).act(ATTR_ON, True), EncCmd(0x10).eq("param", 1)).no_direct(),
    Trans(LightCmd(0).act(ATTR_ON, False), EncCmd(0x10).eq("param", 0)).no_direct(),
    # 照明 status sensor (index 2): follows the same light bit (read-only).
    Trans(StatusCmd(2).act(ATTR_ON, True), EncCmd(0x10).eq("param", 1)).no_direct(),
    Trans(StatusCmd(2).act(ATTR_ON, False), EncCmd(0x10).eq("param", 0)).no_direct(),
    # 换气 (status sensor index 0): arg0 bit of feature mask.
    Trans(StatusCmd(0).act(ATTR_ON, True), EncCmd(0x10).eq("arg0", 1)).no_direct(),
    Trans(StatusCmd(0).act(ATTR_ON, False), EncCmd(0x10).eq("arg0", 0)).no_direct(),
    # 吹风 status sensor (index 1): arg1 bit of feature mask.
    Trans(StatusCmd(1).act(ATTR_ON, True), EncCmd(0x10).eq("arg1", 1)).no_direct(),
    Trans(StatusCmd(1).act(ATTR_ON, False), EncCmd(0x10).eq("arg1", 0)).no_direct(),
    # 吹风 switch (Light index 2): follows the same blower bit.
    Trans(LightCmd(2).act(ATTR_ON, True), EncCmd(0x10).eq("arg1", 1)).no_direct(),
    Trans(LightCmd(2).act(ATTR_ON, False), EncCmd(0x10).eq("arg1", 0)).no_direct(),
    # 换气 switch (Light index 3): follows the ventilation bit (arg0).
    Trans(LightCmd(3).act(ATTR_ON, True), EncCmd(0x10).eq("arg0", 1)).no_direct(),
    Trans(LightCmd(3).act(ATTR_ON, False), EncCmd(0x10).eq("arg0", 0)).no_direct(),
    # 取暖 (heater) uses bit 0x20 (arg2), decoded strictly independently from
    # the blower bit. The 30s protective blower after heater-off only sets
    # arg1; it never touches arg2, so heater state stays correct during it.
    # 取暖 switch (Light index 1): follows arg2 (heater bit).
    Trans(LightCmd(1).act(ATTR_ON, True), EncCmd(0x10).eq("arg2", 1)).no_direct(),
    Trans(LightCmd(1).act(ATTR_ON, False), EncCmd(0x10).eq("arg2", 0)).no_direct(),
    # 取暖 status sensor (Status index 3): follows arg2 (heater bit).
    Trans(StatusCmd(3).act(ATTR_ON, True), EncCmd(0x10).eq("arg2", 1)).no_direct(),
    Trans(StatusCmd(3).act(ATTR_ON, False), EncCmd(0x10).eq("arg2", 0)).no_direct(),
    # 夜灯 (night light, Light index 6): follows arg3 (dec[11]) - its own byte,
    # decoded strictly independently from the dec[12] feature mask.
    Trans(LightCmd(6).act(ATTR_ON, True), EncCmd(0x10).eq("arg3", 1)).no_direct(),
    Trans(LightCmd(6).act(ATTR_ON, False), EncCmd(0x10).eq("arg3", 0)).no_direct(),
    # 夜灯 status sensor (Status index 4): follows arg3 (dec[11]).
    Trans(StatusCmd(4).act(ATTR_ON, True), EncCmd(0x10).eq("arg3", 1)).no_direct(),
    Trans(StatusCmd(4).act(ATTR_ON, False), EncCmd(0x10).eq("arg3", 0)).no_direct(),
    # 干燥 (drying): dec[12] bit0 (0x01) decoded into arg4. Shipped 1.0.1 for
    # on-device test. Both the switch (Light index 7) and the read-only status
    # sensor (Status index 5) follow arg4, exactly like the other features.
    Trans(LightCmd(7).act(ATTR_ON, True), EncCmd(0x10).eq("arg4", 1)).no_direct(),
    Trans(LightCmd(7).act(ATTR_ON, False), EncCmd(0x10).eq("arg4", 0)).no_direct(),
    Trans(StatusCmd(5).act(ATTR_ON, True), EncCmd(0x10).eq("arg4", 1)).no_direct(),
    Trans(StatusCmd(5).act(ATTR_ON, False), EncCmd(0x10).eq("arg4", 0)).no_direct(),
    # 负离子 (ionizer, Light index 4 switch / Status index 6 sensor): follows
    # arg5 (dec[15] bit6). Shipped 1.0.2 for on-device test; bit40 is not fully
    # clean in history, so this may be dropped if real-device test fails.
    Trans(LightCmd(4).act(ATTR_ON, True), EncCmd(0x10).eq("arg5", 1)).no_direct(),
    Trans(LightCmd(4).act(ATTR_ON, False), EncCmd(0x10).eq("arg5", 0)).no_direct(),
    Trans(StatusCmd(6).act(ATTR_ON, True), EncCmd(0x10).eq("arg5", 1)).no_direct(),
    Trans(StatusCmd(6).act(ATTR_ON, False), EncCmd(0x10).eq("arg5", 0)).no_direct(),
    # 摆风 (swing, Light index 5 switch / Status index 7 sensor): follows
    # arg6 (dec[15] bit4 0x10). Verified 2026-12-19: 2D(off)->3D(on), toggle
    # back to 2D; dec[15] shares bit6 with ionizer but the two are independent.
    Trans(LightCmd(5).act(ATTR_ON, True), EncCmd(0x10).eq("arg6", 1)).no_direct(),
    Trans(LightCmd(5).act(ATTR_ON, False), EncCmd(0x10).eq("arg6", 0)).no_direct(),
    Trans(StatusCmd(7).act(ATTR_ON, True), EncCmd(0x10).eq("arg6", 1)).no_direct(),
    Trans(StatusCmd(7).act(ATTR_ON, False), EncCmd(0x10).eq("arg6", 0)).no_direct(),
    # 安心沐浴 (bath): dec[12] bit6 (0x40) decoded into arg7. Both the toggle
    # switch (Light index 8) and the read-only status sensor (Status index 8)
    # follow arg7, exactly like the other features. This bit is emitted only
    # briefly on state change (user pressed on then immediately off), so
    # on-device verification of hold time is pending (test build 1.0.4/1.0.5).
    Trans(LightCmd(8).act(ATTR_ON, True), EncCmd(0x10).eq("arg7", 1)).no_direct(),
    Trans(LightCmd(8).act(ATTR_ON, False), EncCmd(0x10).eq("arg7", 0)).no_direct(),
    Trans(StatusCmd(8).act(ATTR_ON, True), EncCmd(0x10).eq("arg7", 1)).no_direct(),
    Trans(StatusCmd(8).act(ATTR_ON, False), EncCmd(0x10).eq("arg7", 0)).no_direct(),
    # Numeric read-back sensors. copy() moves the decoded arg straight into the
    # entity attribute (factor 1, no eq constraint): temperature from arg8
    # (dec[13], decimal C), blower level from arg9 (dec[16], 1..5), vent level
    # from arg10 (dec[17], 1..5). Status index 9=取暖温度, 10=吹风档位,
    # 11=换气档位. Reverse-only, never transmit.
    # The blower countdown (arg11 / dec[14]) was removed as a sensor in 1.0.12;
    # the decoder still reads it but no entity displays it.
    Trans(StatusCmd(9).act(ATTR_TEMPERATURE), EncCmd(0x10)).copy(ATTR_TEMPERATURE, "arg8").no_direct(),
    Trans(StatusCmd(10).act(ATTR_FAN_LEVEL), EncCmd(0x10)).copy(ATTR_FAN_LEVEL, "arg9").no_direct(),
    Trans(StatusCmd(11).act(ATTR_VENT_LEVEL), EncCmd(0x10)).copy(ATTR_VENT_LEVEL, "arg10").no_direct(),
]

# Bath heater 暖浴舱 001 command codes (真实抓包验证).
# Each entry becomes one button entity in HA. Add more as keys are captured.
TRANS_BATH = [
    # 照明 (Light index 0): toggle 灯, 开/关共用一个码 0x06。
    # 用标准 LightCmd 而不是 DeviceCmd, 这样配对流程的 blink 测试(发 on/off)
    # 以及 config_entities(生成灯实体) 才能正常工作。
    Trans(LightCmd(0).act(ATTR_ON, True), EncCmd(0x06)).no_reverse(),
    Trans(LightCmd(0).act(ATTR_ON, False), EncCmd(0x06)).no_reverse(),
    # 吹风 (Light index 2): toggle 码 0x1D (HA 抓包: 0x1D 控制帧之后状态掩码
    # 立刻变为 0x04 = 吹风 on)。开/关共用 0x1D，每次点击都发此码。
    Trans(LightCmd(2).act(ATTR_ON, True), EncCmd(0x1D)).no_reverse(),
    Trans(LightCmd(2).act(ATTR_ON, False), EncCmd(0x1D)).no_reverse(),
    # 换气 (Light index 3): toggle 码 0x1B. 真机抓包: 只点换气时发 0xFE(通用前置)
    # + 0x1B; vent2.txt 中 0x1B 之后状态位 arg0 从 0 翻到 1 (F00->F10).
    # 0x1B 低字节 bit1(0x02)=换气位, 与 0x1D 的 bit2(0x04)=吹风位对称; 两者
    # XOR=0x06 正是照明 toggle 码。开/关共用 0x1B，每次点击都发此码。
    Trans(LightCmd(3).act(ATTR_ON, True), EncCmd(0x1B)).no_reverse(),
    Trans(LightCmd(3).act(ATTR_ON, False), EncCmd(0x1B)).no_reverse(),
    # 取暖 (Light index 1): toggle 码 0x8C (开/关同码, 每次点击都发此码)。
    # 真机抓包 2026-12-17: 按取暖时空中连续出现 0x8C 控制帧(+0x00 END),
    # 且状态帧 dec[12] 的 bit 0x20 随之置位; 两次证据一致确认 0x8C 为取暖码。
    Trans(LightCmd(1).act(ATTR_ON, True), EncCmd(0x8C)).no_reverse(),
    Trans(LightCmd(1).act(ATTR_ON, False), EncCmd(0x8C)).no_reverse(),
    # 以下四个来自 2026-12-17/18 真机抓包, 均为 toggle(开/关同码, 每次点击都发):
    #   负离子 (Light index 4): 0x43
    #   摆风   (Light index 5): 0x18
    #   夜灯   (Light index 6): 0x08  (状态位 dec[11], 见 STATUS translator)
    #   干燥   (Light index 7): 0x1A  (无专属状态位, 联动取暖 0x8C)
    Trans(LightCmd(4).act(ATTR_ON, True), EncCmd(0x43)).no_reverse(),
    Trans(LightCmd(4).act(ATTR_ON, False), EncCmd(0x43)).no_reverse(),
    Trans(LightCmd(5).act(ATTR_ON, True), EncCmd(0x18)).no_reverse(),
    Trans(LightCmd(5).act(ATTR_ON, False), EncCmd(0x18)).no_reverse(),
    Trans(LightCmd(6).act(ATTR_ON, True), EncCmd(0x08)).no_reverse(),
    Trans(LightCmd(6).act(ATTR_ON, False), EncCmd(0x08)).no_reverse(),
    Trans(LightCmd(7).act(ATTR_ON, True), EncCmd(0x1A)).no_reverse(),
    Trans(LightCmd(7).act(ATTR_ON, False), EncCmd(0x1A)).no_reverse(),
    # 安心沐浴 (Light index 8): 控制码 0x0D. 历史抓包中 0x0D 只在安心沐浴
    # 流程零星出现(曾仅1次、无状态翻转故暂挂); 用户确认 0x0D 就是安心沐浴码,
    # 2026-12-19 要求加入实体。开/关共用 0x0D (toggle), 每次点击都发此码。
    # 状态由 dec[12] bit6 (0x40) 回读, 见 STATUS translator 的 arg7 映射。
    # 注意: 安心沐浴本质是组合流程(取暖30min→换气10min→吹风30s→关机); 本机
    # 只发 0x0D 这一个码, 由设备执行完整流程, HA 自动化流程可停用。
    Trans(LightCmd(8).act(ATTR_ON, True), EncCmd(0x0D)).no_reverse(),
    Trans(LightCmd(8).act(ATTR_ON, False), EncCmd(0x0D)).no_reverse(),
    # 档位升/降 (相对增量码, 吹风/换气共用, 调当前活跃功能的档位):
    #   升档 + = 0x88, 降档 - = 0x81. 真机抓包坐实 2026-12-19:
    #   换气升档批(1→5)只有 0x88 无 0x81; 换气降档批(5→1)只有 0x81 无 0x88;
    #   明文 plain 仅 cmd(plain[3])、无目标档位参数, 故是相对码非绝对档位码。
    # 用 ButtonCmd(base_type="button") 一次性按钮, no_reverse 避免干扰状态回读。
    # 两按钮的 base_type/index 均为 button_0/button_1, 靠 ATTR_CMD 动作值区分码值。
    Trans(ButtonCmd(0).act(ATTR_CMD, ATTR_CMD_LEVEL_UP), EncCmd(0x88)).no_reverse(),
    Trans(ButtonCmd(1).act(ATTR_CMD, ATTR_CMD_LEVEL_DOWN), EncCmd(0x81)).no_reverse(),
    # 注意: 0xFE 曾在夜灯/换气/取暖抓包中均出现(通用前置码, 不改变状态),
    # 非专属控制码, 不使用。温度位(dec[13]/[14])按用户要求暂不实现。
    # TODO: 抓到其它键后在此追加 (温度+/−):
]


CODECS = [
    MideaCodec()
    .id("midea_v0")
    .header(list(MideaCodec.HEADER))
    .ble(0x02, 0xFF)
    .add_translators(TRANS_FAN_LAMP),
    MideaBathCodec()
    .id("midea_bath_v0")
    .header(list(MideaBathCodec.HEADER))
    .ble(0x02, 0xFF)
    .add_translators(TRANS_BATH),
    # Status reader reuses match_id "midea_bath_v0" so the paired device
    # already listens to it (no re-pairing). Distinct codec_id keeps it
    # separate from the command codec. Reverse-only translators sync the
    # light entity to the real device state.
    MideaBathStatusCodec()
    .fid("midea_bath_status_v0", "midea_bath_v0")
    .header(list(MideaBathStatusCodec.HEADER))
    .ble(0x02, 0xFF)
    .add_translators(TRANS_BATH_STATUS),
]
