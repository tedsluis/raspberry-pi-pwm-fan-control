#!/usr/bin/env python3
"""Hardware probe for the fan control line (phase 1 measurements).

Runs inside the container on the Pi; nothing is installed on the host:

    ssh root@PI 'podman run --rm -i --device=/dev/gpiochip0 IMAGE \
        python3 -u - 240 lo hi 100:30' < tools/pwm_probe.py

Arguments: the number of seconds per step, then the steps:

    rel         line released (input)
    pullup      no step: claim the line with the internal pull-up from here on
    lo, hi      line driven low or high
    FREQ:DUTY   software PWM, for example 100:30 for 100 Hz at 30 %

The fan cannot be observed directly, so each step is judged by the CPU
temperature it settles at. The summary gives the mean of the last minute of
each step and the CPU use of this process.

Only the one GPIO line is driven. The line is released on exit. The probe
aborts above 75 degrees Celsius.
"""

import sys
import time

import lgpio

GPIO = 18
CHIP_LABEL = "pinctrl-bcm2711"
TEMP_FILE = "/sys/class/thermal/thermal_zone0/temp"
ABORT_TEMP = 75.0


def temp() -> float:
    with open(TEMP_FILE, encoding="ascii") as handle:
        return int(handle.read()) / 1000


class Probe:
    def __init__(self) -> None:
        self.chip = lgpio.gpiochip_open(0)
        _, _, _, label = lgpio.gpio_get_chip_info(self.chip)
        if label != CHIP_LABEL:
            raise SystemExit(f"chip 0 has label {label!r}, expected {CHIP_LABEL!r}")
        self.claimed = False
        self.pwm_active = False
        self.flags = 0

    def claim(self, level: int) -> None:
        if not self.claimed:
            lgpio.gpio_claim_output(self.chip, GPIO, level, self.flags)
            self.claimed = True

    def level(self, level: int) -> None:
        self.claim(level)
        if self.pwm_active:
            # lgpio 0.2.2.0 rejects frequency 0 ("bad PWM micros"), so a
            # running PWM is replaced by a 0 % or 100 % one.
            lgpio.tx_pwm(self.chip, GPIO, 100, 100 * level)
        else:
            lgpio.gpio_write(self.chip, GPIO, level)

    def pwm(self, freq: float, duty: float) -> None:
        self.claim(0)
        status = lgpio.tx_pwm(self.chip, GPIO, freq, duty)
        self.pwm_active = True
        if status < 0:
            raise SystemExit(f"tx_pwm failed: {lgpio.error_text(status)}")

    def release(self) -> None:
        if self.claimed:
            lgpio.gpio_free(self.chip, GPIO)
            self.claimed = False
            self.pwm_active = False

    def close(self) -> None:
        self.release()
        lgpio.gpiochip_close(self.chip)


def hold(label: str, seconds: int) -> tuple[str, float, float, float]:
    """Run one step; return label, start temperature, settled mean, CPU %."""
    print(f">>> {time.strftime('%H:%M:%S')}  {label}  ({seconds} s)", flush=True)
    cpu_start, wall_start = time.process_time(), time.monotonic()
    start = temp()
    samples = []
    for second in range(1, seconds + 1):
        time.sleep(1)
        samples.append(temp())
        if samples[-1] > ABORT_TEMP:
            raise SystemExit("temperature above limit, aborting")
        if second % 20 == 0:
            recent = samples[-20:]
            print(f"    {second:4d} s  temp {sum(recent) / len(recent):.1f}", flush=True)
    cpu = (time.process_time() - cpu_start) / (time.monotonic() - wall_start) * 100
    settled = samples[-60:]
    return label, start, sum(settled) / len(settled), cpu


def main() -> None:
    seconds, steps = int(sys.argv[1]), sys.argv[2:]
    probe = Probe()
    results = []
    try:
        for step in steps:
            if step == "pullup":
                probe.flags = lgpio.SET_PULL_UP
                continue
            if step == "rel":
                probe.release()
            elif step in ("lo", "hi"):
                probe.level(int(step == "hi"))
            else:
                freq, duty = step.split(":")
                probe.pwm(float(freq), float(duty))
            results.append(hold(step, seconds))
    finally:
        probe.close()
        print(f">>> {time.strftime('%H:%M:%S')}  done, line released")
        print(f"{'step':>12} {'start':>6} {'settled':>8} {'cpu %':>6}")
        for label, start, settled, cpu in results:
            print(f"{label:>12} {start:6.1f} {settled:8.1f} {cpu:6.1f}")


if __name__ == "__main__":
    main()
