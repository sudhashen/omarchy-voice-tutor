#!/usr/bin/env python3
"""Make the two soft ticks: tick_open.wav (mic opened, rising) and tick_send.wav (sent, falling)."""
import math, struct, wave, os
HERE = os.path.dirname(os.path.abspath(__file__))
def tone(name, f1, f2, ms=70, vol=0.25, rate=24000):
    n = int(rate * ms / 1000)
    with wave.open(os.path.join(HERE, name), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        ph = 0.0
        for i in range(n):
            f = f1 + (f2 - f1) * i / n
            ph += 2 * math.pi * f / rate
            env = math.sin(math.pi * i / n) ** 2
            w.writeframes(struct.pack("<h", int(32767 * vol * env * math.sin(ph))))
tone("tick_open.wav", 700, 1000)
tone("tick_send.wav", 1000, 650)
