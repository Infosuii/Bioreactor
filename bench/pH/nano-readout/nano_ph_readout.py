#!/usr/bin/env python3
"""Laptop-only pH estimate from a separately calibrated RigBench Nano ESP32."""
import argparse
import math
import os
import re
import select
import statistics
import sys
import time

# Match the checked-in RigBench printStatus format, not gateway or synthetic data.
LINE = re.compile(r"RPM=[^|]* \| pumps=([^|]+) \| pH input=(\d+(?:\.\d+)?) mV$")
PORT = re.compile(r"/dev/tty(?:ACM|USB)\d+$")


def value(text, lo, hi):
    x = float(text)
    if not math.isfinite(x) or not lo <= x <= hi:
        raise ValueError(f"expected a number from {lo} to {hi}")
    return x


def calibration(p1, mv1, p2, mv2):
    if p1 == p2 or abs(mv2 - mv1) < 5:
        raise ValueError("The two buffers need different pH labels and readings at least 5 mV apart.")
    return lambda mv: p1 + (p2 - p1) * (mv - mv1) / (mv2 - mv1)


class Probe:
    def __init__(self, path):
        import termios
        import tty
        if not PORT.fullmatch(path):
            raise ValueError("Select the actual /dev/ttyACM# or /dev/ttyUSB# for the RigBench Nano.")
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            tty.setraw(self.fd)
            config = termios.tcgetattr(self.fd)
            config[4] = config[5] = termios.B115200
            termios.tcsetattr(self.fd, termios.TCSANOW, config)
            self.pending = b""
        except BaseException:
            self.close()
            raise

    def close(self):
        os.close(self.fd)

    def read(self, deadline):
        while time.monotonic() < deadline:
            while b"\n" in self.pending:
                raw, self.pending = self.pending.split(b"\n", 1)
                m = LINE.fullmatch(raw.decode(errors="replace").strip())
                if m:
                    if m.group(1).strip().lower() != "off":
                        raise ValueError("RigBench reports an active pump; use the probe-only setup with pump power off.")
                    return value(m.group(2), 0, 3300)
            ready, _, _ = select.select([self.fd], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                break
            b = os.read(self.fd, 1024)
            if not b:
                raise OSError("Nano serial device disconnected")
            self.pending = (self.pending + b)[-4096:]
        raise TimeoutError("No matching RigBench reading. Check the board, sketch and port, or use --manual.")

    def begin(self):
        # The only two messages this tool can send. Neither drives an output.
        os.write(self.fd, b"STATUS\n")
        try:
            self.read(time.monotonic() + 2)
        except TimeoutError:
            os.write(self.fd, b"STATUS\n")  # USB may have reset the board on open.
            self.read(time.monotonic() + 4)
        os.write(self.fd, b"STREAM-ON\n")

    def capture(self):
        import termios
        self.pending = b""
        termios.tcflush(self.fd, termios.TCIFLUSH)
        deadline = time.monotonic() + 11
        vals = [self.read(deadline) for _ in range(5)]
        mid = statistics.median(vals)
        if max(vals) - min(vals) > 8:
            raise ValueError("Signal was still moving (>8 mV across five samples). Let it settle and restart.")
        return mid


def estimate(fit, mv, refs):
    if not min(refs) <= mv <= max(refs):
        return "out of calibration span (no pH reported)"
    return f"pH {fit(mv):.2f} estimated"


def ref(index, probe):
    label = value(input(f"Buffer {index} labelled pH (e.g. {'4.00' if index == 1 else '7.00'}): "), 0, 14)
    if probe:
        input("When the signal has settled in this buffer, press Enter to sample 5 readings. ")
        mv = probe.capture()
    else:
        mv = value(input("Type a stable mV reading from this Nano: "), 0, 3300)
    print(f"Saved pH {label:.2f} at {mv:.1f} mV. Rinse before changing samples.", flush=True)
    return label, mv


def run(probe):
    print("Nano pH display | water teaching rig | leave pump and heater power off")
    print("Use two staff-supplied labelled buffers on this same Nano/probe. No Uno coefficients.", flush=True)
    if probe:
        probe.begin()
    p1, mv1 = ref(1, probe)
    p2, mv2 = ref(2, probe)
    fit = calibration(p1, mv1, p2, mv2)
    print("Calibration set. This is a two-point estimate, not an independent accuracy check.", flush=True)
    print("Rinse, move to the sample, let it settle; Ctrl+C to exit.", flush=True)
    while True:
        if probe:
            mv = probe.read(time.monotonic() + 5)
        else:
            raw = input("Type current mV (or q to quit): ").strip()
            if raw.lower() == "q":
                break
            try:
                mv = value(raw, 0, 3300)
            except ValueError:
                print("Enter the numeric mV value from RigBench, or q.")
                continue
        label = "Live" if probe else "Manual entry"
        print(f"{label}: {estimate(fit, mv, (mv1, mv2))}  |  {mv:.0f} mV", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--port", help="Linux path to the Nano already running GitHub RigBench")
    group.add_argument("--manual", action="store_true", help="type mV readings from Serial Monitor; no board access")
    args = parser.parse_args()
    probe = None
    try:
        if args.port:
            probe = Probe(args.port)
        run(probe)
        return 0
    except (EOFError, KeyboardInterrupt):
        print("\nReadout stopped.")
        return 0
    except (ValueError, OSError) as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 1
    finally:
        if probe:
            probe.close()


if __name__ == "__main__":
    sys.exit(main())
