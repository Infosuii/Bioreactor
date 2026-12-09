"""Write seeded synthetic JSON Lines captures for offline replay."""

import argparse
import json
from pathlib import Path
import random


THERM = "therm_voltage_bias"
PH = "ph_offset_bias"
HEATER = "heater_power_loss"


def effect(index, start, end):
    if index < start:
        return 0.0
    if index < end:
        return min(1.0, (index - start + 1) / 8)
    return max(0.0, 1 - (index - end + 1) / 8)


def summary(mean, half_range):
    return {key: round(value, 5) for key, value in
            (("mean", mean), ("min", mean - half_range), ("max", mean + half_range))}


def samples(seed, epoch, length, episodes=()):
    rng = random.Random(seed)
    for index in range(length):
        strength = dict.fromkeys((THERM, PH, HEATER), 0.0)
        counts, active = {}, []
        for label, start, end, amplitude in episodes:
            strength[label] += amplitude * effect(index, start, end)
            if start <= index < end:
                counts[label] = 3 if index == end - 1 else 10
                if index < end - 1:
                    active.append(label)
        # Include a brief clean excursion in the evaluation captures.
        transient = 0.6 if episodes and 14 <= index < 17 else 0
        elapsed = epoch + index
        temperature = (30 - 0.06 + rng.gauss(0, 0.075)
                       + strength[THERM] - strength[HEATER] * 0.2 + transient)
        ph = 6.9 + rng.gauss(0, 0.025) + strength[PH]
        rpm = 600 + rng.gauss(0, 4.0)
        heater = 0.42 + rng.gauss(0, 0.018) - strength[THERM] * 0.05 + strength[HEATER] * 0.2
        yield {
            "window": {"start": elapsed, "end": elapsed + 1, "seconds": 1, "samples": 10},
            "temperature_C": summary(temperature, 0.02),
            "pH": summary(ph, 0.01),
            "rpm": summary(rpm, 1.5),
            "actuators_avg": {
                "heater_pwm": round(heater, 5),
                "motor_pwm": round(0.32 + rng.gauss(0, 0.01), 5),
                "acid_pwm": round(max(0, 0.006 + rng.gauss(0, 0.001)), 5),
                "base_pwm": round(max(0, 0.004 + rng.gauss(0, 0.001)), 5),
            },
            "setpoints": {"temperature_C": 30.0, "pH": 6.9, "rpm": 600.0},
            "faults": {"last_active": active, "counts": counts},
        }


def write_fixtures(directory):
    epoch = 1_800_000_000
    cases = {
        "synthetic_nofaults_fit.jsonl": samples(171, epoch, 240),
        "synthetic_nofaults_validation.jsonl": samples(172, epoch + 300, 160),
        "synthetic_single_fault.jsonl": samples(
            173, epoch + 600, 240, ((THERM, 45, 78, -0.65), (THERM, 145, 170, -0.21)),
        ),
        "synthetic_three_faults.jsonl": samples(
            174, epoch + 900, 240, ((THERM, 35, 69, -0.65), (PH, 60, 108, 0.23),
                                    (HEATER, 140, 183, 0.64)),
        ),
    }
    directory.mkdir(parents=True, exist_ok=True)
    for name in cases:
        if (directory / name).exists():
            raise FileExistsError(directory / name)
    for name, capture in cases.items():
        with (directory / name).open("x", encoding="utf-8") as stream:
            for sample in capture:
                stream.write(json.dumps(sample) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Directory for four new synthetic captures")
    args = parser.parse_args()
    try:
        write_fixtures(args.directory)
    except OSError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
