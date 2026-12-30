#!/usr/bin/env python3
"""Hardware probe for the fan control line (phase 1 measurements).

Runs inside the container on the Pi; nothing is installed on the host:

    ssh root@PI 'podman run --rm -i --device=/dev/gpiochip0 IMAGE \
        python3 -u - states' < tools/pwm_probe.py

Modes:
    states            released, 100 %, 0 %, 100 %, released
    freqs F1 F2 ...   50 % duty at each frequency, reports CPU use
    start FREQ D1 ... from standstill to each duty at FREQ
    duty FREQ D1 ...  each duty at FREQ without stopping in between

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

    def claim(self, level: int) -> None:
        if not self.claimed:
            lgpio.gpio_claim_output(self.chip, GPIO, level)
            self.claimed = True

    def level(self, level: int) -> None:
        self.claim(level)
        lgpio.tx_pwm(self.chip, GPIO, 0, 0)
        lgpio.gpio_write(self.chip, GPIO, level)

    def pwm(self, freq: float, duty: float) -> None:
        self.claim(0)
        status = lgpio.tx_pwm(self.chip, GPIO, freq, duty)
        if status < 0:
            raise SystemExit(f"tx_pwm failed: {lgpio.error_text(status)}")

    def release(self) -> None:
        if self.claimed:
            lgpio.tx_pwm(self.chip, GPIO, 0, 0)
            lgpio.gpio_free(self.chip, GPIO)
            self.claimed = False

    def close(self) -> None:
        self.release()
        lgpio.gpiochip_close(self.chip)


def hold(label: str, seconds: int) -> None:
    """Announce a step, wait, and report CPU use of this process."""
    print(f"\n>>> {time.strftime('%H:%M:%S')}  {label}  ({seconds} s)", flush=True)
    cpu_start, wall_start = time.process_time(), time.monotonic()
    for remaining in range(seconds, 0, -1):
        time.sleep(1)
        now = temp()
        print(f"    {remaining:2d}  temp {now:.1f}", flush=True)
        if now > ABORT_TEMP:
            raise SystemExit("temperature above limit, aborting")
    cpu = (time.process_time() - cpu_start) / (time.monotonic() - wall_start) * 100
    print(f"    cpu of this process: {cpu:.1f} % of one core", flush=True)


def main() -> None:
    mode, args = sys.argv[1], sys.argv[2:]
    probe = Probe()
    try:
        if mode == "states":
            hold("1. line RELEASED (as it is now)", 10)
            probe.level(1)
            hold("2. line HIGH = duty 100 %", 10)
            probe.level(0)
            hold("3. line LOW = duty 0 %", 15)
            probe.level(1)
            hold("4. line HIGH = duty 100 %", 6)
            probe.release()
            hold("5. line RELEASED again", 10)
        elif mode == "freqs":
            for number, freq in enumerate(args, 1):
                probe.pwm(float(freq), 50)
                hold(f"{number}. PWM {freq} Hz, duty 50 %", 10)
        elif mode == "start":
            freq = float(args[0])
            for number, duty in enumerate(args[1:], 1):
                probe.level(0)
                hold(f"{number}a. stop (duty 0 %)", 5)
                probe.pwm(freq, float(duty))
                hold(f"{number}b. start at duty {duty} %, {freq:g} Hz", 8)
        elif mode == "duty":
            freq = float(args[0])
            for number, duty in enumerate(args[1:], 1):
                probe.pwm(freq, float(duty))
                hold(f"{number}. duty {duty} %, {freq:g} Hz", 8)
        else:
            raise SystemExit(__doc__)
    finally:
        probe.close()
        print(f"\n>>> {time.strftime('%H:%M:%S')}  done, line released", flush=True)


if __name__ == "__main__":
    main()
