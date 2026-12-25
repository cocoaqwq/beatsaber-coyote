"""DG-LAB Coyote 3.0 Bluetooth protocol helpers.

Official spec: https://github.com/dungeonlab-open/dglab-bluetooth-protocol
"""

from __future__ import annotations

WRITE_UUID = "0000150a-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000150b-0000-1000-8000-00805f9b34fb"
BATTERY_UUID = "00001500-0000-1000-8000-00805f9b34fb"
DEVICE_NAME = "47L121000"

MAX_CHANNEL_POWER = 200
MAX_PULSE_INTENSITY = 100
MIN_PULSE_FREQ = 10
MAX_PULSE_FREQ = 240

# Absolute set for both channels: 0b11 for A, 0b11 for B.
MODE_SET_BOTH = 0b1111
MODE_UNCHANGED = 0b0000


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def encode_frequency(input_value: int) -> int:
    """Map an app frequency in 10-1000 to the 10-240 value sent on the wire."""
    value = int(input_value)
    if 10 <= value <= 100:
        return value
    if 101 <= value <= 600:
        return (value - 100) // 5 + 100
    if 601 <= value <= 1000:
        return (value - 600) // 10 + 200
    return MIN_PULSE_FREQ


def build_bf(
    soft_limit_a: int,
    soft_limit_b: int,
    freq_balance_a: int = 128,
    freq_balance_b: int = 128,
    intensity_balance_a: int = 128,
    intensity_balance_b: int = 128,
) -> bytes:
    return bytes(
        [
            0xBF,
            clamp(soft_limit_a, 0, MAX_CHANNEL_POWER),
            clamp(soft_limit_b, 0, MAX_CHANNEL_POWER),
            clamp(freq_balance_a, 0, 255),
            clamp(freq_balance_b, 0, 255),
            clamp(intensity_balance_a, 0, 255),
            clamp(intensity_balance_b, 0, 255),
        ]
    )


def build_b0(
    *,
    sequence: int,
    mode: int,
    strength_a: int,
    strength_b: int,
    freq_a: list[int],
    intensity_a: list[int],
    freq_b: list[int],
    intensity_b: list[int],
) -> bytes:
    if not (len(freq_a) == len(intensity_a) == len(freq_b) == len(intensity_b) == 4):
        raise ValueError("Each channel needs 4 frequency and 4 intensity values")

    seq = sequence & 0x0F
    interp = mode & 0x0F
    packet = bytearray(20)
    packet[0] = 0xB0
    packet[1] = (seq << 4) | interp
    packet[2] = clamp(strength_a, 0, MAX_CHANNEL_POWER)
    packet[3] = clamp(strength_b, 0, MAX_CHANNEL_POWER)
    packet[4:8] = bytes(clamp(v, MIN_PULSE_FREQ, MAX_PULSE_FREQ) for v in freq_a)
    packet[8:12] = bytes(clamp(v, 0, MAX_PULSE_INTENSITY) for v in intensity_a)
    packet[12:16] = bytes(clamp(v, MIN_PULSE_FREQ, MAX_PULSE_FREQ) for v in freq_b)
    packet[16:20] = bytes(clamp(v, 0, MAX_PULSE_INTENSITY) for v in intensity_b)
    return bytes(packet)


def silent_channels(freq: int) -> tuple[list[int], list[int]]:
    encoded = encode_frequency(freq) if freq > MAX_PULSE_FREQ else clamp(freq, MIN_PULSE_FREQ, MAX_PULSE_FREQ)
    return [encoded] * 4, [0, 0, 0, 0]


def active_channels(freq: int, pulse_intensity: int) -> tuple[list[int], list[int]]:
    encoded = encode_frequency(freq) if freq > MAX_PULSE_FREQ else clamp(freq, MIN_PULSE_FREQ, MAX_PULSE_FREQ)
    intensity = clamp(pulse_intensity, 0, MAX_PULSE_INTENSITY)
    return [encoded] * 4, [intensity] * 4


def parse_b1(data: bytes) -> tuple[int, int, int] | None:
    if len(data) < 4 or data[0] != 0xB1:
        return None
    return data[1], data[2], data[3]
