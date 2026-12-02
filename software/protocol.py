from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Frame:
    seq: int
    device_us: int
    sensors: tuple
    rpr_seq: int
    rpr_off: int
    rpr_on: int
    acquisition_us: int
    missed: int
    tx_dropped: int
    flags: int

    def encode(self):
        return ','.join(map(str, ['D', 1, self.seq, self.device_us, *self.sensors,
                                self.rpr_seq, self.rpr_off, self.rpr_on, self.acquisition_us,
                                self.missed, self.tx_dropped, self.flags])) + '\n'


def decode(line):
    if isinstance(line, bytes):
        line = line.decode('ascii')
    values = line.strip().split(',')
    if len(values) != 16 or values[:2] != ['D', '1']:
        raise ValueError('Expected 16-field D,1 frame')
    try:
        counters = [int(x) for x in values[2:4]]
        sensors = tuple(float(x) for x in values[4:9])
        rest = [int(x) for x in values[9:]]
    except ValueError as exc:
        raise ValueError('Expected numeric sensors and integer counters/ADC fields') from exc
    if any(not math.isfinite(x) or not 0 <= x <= 65535 for x in sensors):
        raise ValueError('Sensor value outside unsigned 16-bit range')
    if any(not 0 <= x <= 0xffffffff for x in counters + rest) or rest[-1] > 3:
        raise ValueError('Counter width or flags invalid')
    if any(x > 4095 for x in rest[1:3]):
        raise ValueError('12-bit ADC overflow')
    return Frame(*counters, sensors, *rest)



class Clock:
    """Unwrap micros(); reject resets and duplicate/out-of-order frames."""
    def __init__(self):
        self.previous = None
        self.seq = None
        self.elapsed_us = 0

    def update(self, frame):
        if self.previous is not None:
            delta = (frame.device_us - self.previous) & 0xffffffff
            ds = (frame.seq - self.seq) & 0xffffffff
            if delta == 0 or delta >= 0x80000000 or ds == 0 or ds >= 0x80000000:
                raise ValueError('Device reset, duplicate, or out-of-order frame; start a new capture')
            self.elapsed_us += delta
        self.previous, self.seq = frame.device_us, frame.seq
        return self.elapsed_us / 1e6
