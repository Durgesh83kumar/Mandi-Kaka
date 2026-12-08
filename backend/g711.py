"""Phone audio (G.711 A-law, 8 kHz) to and from the 16-bit audio that Gemini uses."""
from array import array


def _decode_byte(value):
    value ^= 0x55
    exponent = (value >> 4) & 0x07
    magnitude = ((value & 0x0F) << 4) + 8
    if exponent:
        magnitude = (magnitude + 0x100) << (exponent - 1)
    return magnitude if value & 0x80 else -magnitude


def _encode_sample(sample):
    mask = 0xD5 if sample >= 0 else 0x55
    magnitude = sample if sample >= 0 else -sample - 1
    exponent = max(0, magnitude.bit_length() - 8)
    mantissa = (magnitude >> (exponent + 3 if exponent else 4)) & 0x0F
    return ((exponent << 4) | mantissa) ^ mask


_DECODE = [_decode_byte(value) for value in range(256)]


class FromPhone:
    """A-law 8 kHz to 16-bit 16 kHz, filling in a sample between each pair."""

    def __init__(self):
        self.last = 0

    def convert(self, data):
        output = array("h")
        for value in data:
            sample = _DECODE[value]
            output.append((self.last + sample) // 2)
            output.append(sample)
            self.last = sample
        return output.tobytes()


class ToPhone:
    """16-bit 24 kHz to A-law 8 kHz, averaging every three samples."""

    def __init__(self):
        self.left = array("h")

    def convert(self, pcm):
        samples = self.left + array("h", pcm[:len(pcm) - len(pcm) % 2])
        whole = len(samples) - len(samples) % 3
        self.left = samples[whole:]
        return bytes(_encode_sample(sum(samples[i:i + 3]) // 3) for i in range(0, whole, 3))
