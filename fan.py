#!/usr/bin/env python3
"""Control a Raspberry Pi fan with software PWM, based on the CPU temperature.

The fan's control lead is driven through the GPIO character device
(/dev/gpiochipN) with the lgpio module. The script is written to fail safe as
far as software can: when it stops, fails or cannot read the temperature, it
asks for full speed, and it leaves the line pulled high when it is gone.

Originally based on https://github.com/DriftKingTW/Raspberry-Pi-PWM-Fan-Control
"""

from __future__ import annotations

import argparse
import contextlib
import glob
import logging
import math
import os
import re
import select
import signal
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from types import ModuleType
from typing import Any

__version__ = "2.1.1"

FAN_OFF = 0.0
FAN_MAX = 100.0

# lgpio accepts 0.1 to 10000 Hz for software PWM.
PWM_FREQ_MIN = 0.1
PWM_FREQ_MAX = 10000.0

# Labels of the GPIO chip that carries the 40-pin header.
HEADER_CHIP_LABELS = ("pinctrl-bcm2711", "pinctrl-bcm2835")

DEFAULT_TEMP_FILE = "/sys/class/thermal/thermal_zone0/temp"
DEFAULT_METRICS_FILE = "/var/lib/node_exporter/fan-metrics.prom"

log = logging.getLogger("fan")


@dataclass(frozen=True)
class Config:
    """Settings of one run, after validation."""

    min_temp: float = 40.0
    max_temp: float = 60.0
    fan_low: float = 20.0
    fan_high: float = 100.0
    wait_time: float = 1.0
    pwm_gpio: int = 18
    pwm_freq: float = 10000.0
    node_exporter: bool = False
    verbose: bool = False
    hysteresis: float = 2.0
    kick_time: float = 0.0
    status_time: float = 3600.0
    gpio_chip: int | None = None
    pull_up: bool = True
    temp_file: str = DEFAULT_TEMP_FILE
    metrics_file: str = DEFAULT_METRICS_FILE


def build_parser() -> argparse.ArgumentParser:
    """Return the command line parser."""
    defaults = Config()
    parser = argparse.ArgumentParser(
        prog="fan.py",
        description="Control a Raspberry Pi fan with software PWM, based on "
        "the CPU temperature. On a stop or a failure the fan is set to full speed.",
    )
    parser.add_argument(
        "--min-temp",
        type=float,
        default=defaults.min_temp,
        metavar="C",
        help="temperature at which the fan starts, at --fan-low (default: %(default)g)",
    )
    parser.add_argument(
        "--max-temp",
        type=float,
        default=defaults.max_temp,
        metavar="C",
        help="temperature at which the fan reaches --fan-high; "
        "above it the fan runs at 100 %% (default: %(default)g)",
    )
    parser.add_argument(
        "--fan-low",
        type=float,
        default=defaults.fan_low,
        metavar="PCT",
        help="duty cycle at --min-temp (default: %(default)g)",
    )
    parser.add_argument(
        "--fan-high",
        type=float,
        default=defaults.fan_high,
        metavar="PCT",
        help="duty cycle at --max-temp (default: %(default)g)",
    )
    parser.add_argument(
        "--wait-time",
        type=float,
        default=defaults.wait_time,
        metavar="SEC",
        help="seconds between two readings (default: %(default)g)",
    )
    parser.add_argument(
        "--pwm-gpio",
        type=int,
        default=defaults.pwm_gpio,
        metavar="N",
        help="GPIO (BCM number) of the control lead; 18 is pin 12 (default: %(default)d)",
    )
    parser.add_argument(
        "--pwm-freq",
        type=float,
        default=defaults.pwm_freq,
        metavar="HZ",
        help="PWM frequency, 0.1 to 10000. High frequencies cost CPU time: "
        "about 100 suits the official Case Fan (default: %(default)g)",
    )
    parser.add_argument(
        "--node-exporter",
        action="store_true",
        help="write metrics for the node-exporter textfile collector to --metrics-file",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every reading")
    parser.add_argument(
        "--hysteresis",
        type=float,
        default=defaults.hysteresis,
        metavar="C",
        help="a running fan stops only below --min-temp minus this value; "
        "0 gives the behaviour of version 1 (default: %(default)g)",
    )
    parser.add_argument(
        "--kick-time",
        type=float,
        default=defaults.kick_time,
        metavar="SEC",
        help="run at 100 %% for this long when the fan starts from standstill "
        "and at the first reading; 0 disables it (default: %(default)g)",
    )
    parser.add_argument(
        "--status-time",
        type=float,
        default=defaults.status_time,
        metavar="SEC",
        help="log the temperature and the fan speed once in this many seconds, "
        "as a sign of life; 0 disables it (default: %(default)g)",
    )
    parser.add_argument(
        "--gpio-chip",
        type=int,
        default=None,
        metavar="N",
        help="number of the GPIO chip (/dev/gpiochipN). By default the chip is "
        "found by its label, and a chip with an unknown label is refused",
    )
    parser.add_argument(
        "--no-pull-up",
        dest="pull_up",
        action="store_false",
        help="do not enable the internal pull-up on the control line. The "
        "pull-up makes the fan run when the line is released",
    )
    parser.add_argument(
        "--temp-file",
        default=defaults.temp_file,
        metavar="PATH",
        help="file with the temperature in millidegrees (default: %(default)s)",
    )
    parser.add_argument(
        "--metrics-file",
        default=defaults.metrics_file,
        metavar="PATH",
        help="metrics file for --node-exporter (default: %(default)s)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def parse_args(argv: Sequence[str] | None = None) -> Config:
    """Parse and validate the command line; exit with status 2 on an error."""
    parser = build_parser()
    args = parser.parse_args(argv)
    config = Config(**vars(args))

    numbers = {
        "--min-temp": config.min_temp,
        "--max-temp": config.max_temp,
        "--fan-low": config.fan_low,
        "--fan-high": config.fan_high,
        "--wait-time": config.wait_time,
        "--pwm-freq": config.pwm_freq,
        "--hysteresis": config.hysteresis,
        "--kick-time": config.kick_time,
        "--status-time": config.status_time,
    }
    for option, value in numbers.items():
        if not math.isfinite(value):
            parser.error(f"{option} must be a finite number")
    if config.min_temp >= config.max_temp:
        parser.error("--min-temp must be lower than --max-temp")
    if not FAN_OFF <= config.fan_low <= FAN_MAX:
        parser.error("--fan-low must be between 0 and 100")
    if not FAN_OFF <= config.fan_high <= FAN_MAX:
        parser.error("--fan-high must be between 0 and 100")
    if config.fan_low > config.fan_high:
        parser.error("--fan-low must not be higher than --fan-high")
    if config.wait_time <= 0:
        parser.error("--wait-time must be greater than 0")
    if not PWM_FREQ_MIN <= config.pwm_freq <= PWM_FREQ_MAX:
        parser.error("--pwm-freq must be between 0.1 and 10000")
    if config.pwm_gpio < 0:
        parser.error("--pwm-gpio must not be negative")
    if config.gpio_chip is not None and config.gpio_chip < 0:
        parser.error("--gpio-chip must not be negative")
    if config.hysteresis < 0:
        parser.error("--hysteresis must not be negative")
    if config.kick_time < 0:
        parser.error("--kick-time must not be negative")
    if config.status_time < 0:
        parser.error("--status-time must not be negative")
    return config


def read_temperature(path: str) -> float:
    """Return the CPU temperature in degrees Celsius.

    Raises OSError or ValueError when the file cannot be read or parsed.
    """
    with open(path, encoding="ascii") as handle:
        temperature = int(handle.readline().strip()) / 1000
    if not -50 <= temperature <= 150:
        raise ValueError(f"implausible temperature {temperature}")
    return temperature


def compute_duty(temp: float, config: Config, fan_on: bool) -> float:
    """Return the duty cycle (0 to 100) for a temperature.

    Below --min-temp the fan is off, above --max-temp it runs at 100 %, and in
    between the duty rises from --fan-low to --fan-high in steps of one degree.
    A fan that is already running stops only below --min-temp minus the
    hysteresis; until then it stays at --fan-low.
    """
    if temp > config.max_temp:
        return FAN_MAX
    if temp == config.max_temp:
        # The steps of one degree do not end here when the range is not a
        # whole number of degrees.
        return config.fan_high
    if temp < config.min_temp:
        if fan_on and config.hysteresis > 0 and temp >= config.min_temp - config.hysteresis:
            return config.fan_low
        return FAN_OFF
    step = (config.fan_high - config.fan_low) / (config.max_temp - config.min_temp)
    duty = config.fan_low + round(temp - config.min_temp) * step
    return min(max(duty, config.fan_low), config.fan_high)


def format_duty(duty: float) -> str:
    """Format a duty cycle for the log: at most one decimal."""
    return f"{round(duty, 1):g}"


def format_number(value: float) -> str:
    """Format a number for the metrics file."""
    if math.isnan(value):
        return "NaN"
    return f"{value:g}"


def format_metrics(duty: float, temp: float, config: Config) -> str:
    """Return the metrics in the Prometheus text format."""
    metrics = (
        ("raspberry_fan_speed", "Fan duty cycle in percent.", duty),
        ("raspberry_fan_temp", "CPU temperature in degrees Celsius.", temp),
        ("raspberry_fan_min_temp", "Temperature at which the fan starts.", config.min_temp),
        ("raspberry_fan_max_temp", "Temperature of the highest duty.", config.max_temp),
        ("raspberry_fan_fan_low", "Duty cycle at the minimum temperature.", config.fan_low),
        ("raspberry_fan_fan_high", "Duty cycle at the maximum temperature.", config.fan_high),
        ("raspberry_fan_wait_time", "Seconds between two readings.", config.wait_time),
        ("raspberry_fan_pwm_gpio", "GPIO number of the control line.", config.pwm_gpio),
        ("raspberry_fan_freq", "PWM frequency in hertz.", config.pwm_freq),
    )
    lines = []
    for name, description, value in metrics:
        lines.append(f"# HELP {name} {description}")
        lines.append(f"# TYPE {name} gauge")
        lines.append(f"{name} {format_number(value)}")
    return "\n".join(lines) + "\n"


def write_metrics(path: str, text: str) -> None:
    """Replace the metrics file atomically.

    The temporary file is in the same directory, so the rename cannot cross a
    file system, and its name does not end in .prom, so the textfile collector
    ignores it. It is created exclusively under a name that cannot be
    predicted, so nothing that another user put in the directory is followed
    or overwritten.
    """
    directory, name = os.path.split(path)
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{name}.", suffix=".tmp", dir=directory or "."
    )
    try:
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(text)
            os.fchmod(handle.fileno(), 0o644)
        os.replace(temporary, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def chip_numbers(pattern: str = "/dev/gpiochip*") -> list[int]:
    """Return the numbers of the GPIO chips that are visible."""
    numbers = []
    for device in glob.glob(pattern):
        match = re.search(r"gpiochip(\d+)$", device)
        if match:
            numbers.append(int(match.group(1)))
    return sorted(numbers)


def open_chip(gpio: ModuleType | Any, forced: int | None, candidates: Sequence[int]) -> int:
    """Open the GPIO chip with the header pins and return its handle.

    A forced chip number is used as it is. Otherwise the first visible chip
    with a known label is used. Without such a chip a RuntimeError is raised
    that says what was found: line 18 of an unknown chip may be connected to
    anything.
    """
    if forced is not None:
        log.info("using GPIO chip %d (forced)", forced)
        return int(gpio.gpiochip_open(forced))
    unopened = []
    unknown = []
    for number in candidates:
        try:
            handle = gpio.gpiochip_open(number)
        except Exception as error:
            log.debug("GPIO chip %d cannot be opened: %s", number, error)
            unopened.append(f"/dev/gpiochip{number} ({error})")
            continue
        try:
            label = str(gpio.gpio_get_chip_info(handle)[3])
        except Exception as error:
            log.debug("GPIO chip %d cannot be identified: %s", number, error)
            label = ""
        if label in HEADER_CHIP_LABELS:
            log.info("using GPIO chip %d (%s)", number, label)
            return int(handle)
        unknown.append(f"chip {number} is {label!r}" if label else f"chip {number} has no label")
        with contextlib.suppress(Exception):
            gpio.gpiochip_close(handle)
    raise RuntimeError(chip_not_found(unopened, unknown))


def chip_not_found(unopened: Sequence[str], unknown: Sequence[str]) -> str:
    """Return the message for a start without a usable GPIO chip."""
    if not unopened and not unknown:
        return (
            "no GPIO device (/dev/gpiochip*) found; in a container pass it "
            "with --device=/dev/gpiochip0"
        )
    if not unknown:
        return (
            "cannot open "
            + ", ".join(unopened)
            + "; check the permissions on the device (with SELinux: the "
            "boolean container_use_devices)"
        )
    message = (
        "no GPIO chip with a known label ("
        + ", ".join(HEADER_CHIP_LABELS)
        + ") found: "
        + ", ".join(unknown)
    )
    if unopened:
        message += "; cannot open " + ", ".join(unopened)
    return message + "; pass the device of the header chip or name the chip with --gpio-chip"


class Fan:
    """The control line of the fan."""

    def __init__(self, gpio: ModuleType | Any, config: Config, candidates: Sequence[int]):
        self._gpio = gpio
        self._config = config
        self._duty: float | None = None
        self._claimed = False
        self._chip = open_chip(gpio, config.gpio_chip, candidates)
        try:
            # Start high: the fan runs until the first reading. With the
            # pull-up the fan also runs whenever the line is released, however
            # this process ends.
            flags = gpio.SET_PULL_UP if config.pull_up else 0
            gpio.gpio_claim_output(self._chip, config.pwm_gpio, 1, flags)
            self._claimed = True
            self.set_duty(FAN_MAX)
        except BaseException:
            self.close()
            raise

    @property
    def duty(self) -> float | None:
        """The duty cycle that was set last."""
        return self._duty

    def set_duty(self, duty: float) -> bool:
        """Set the duty cycle; return whether it changed."""
        if duty == self._duty:
            return False
        self._gpio.tx_pwm(self._chip, self._config.pwm_gpio, self._config.pwm_freq, duty)
        self._duty = duty
        return True

    def full_speed(self) -> bool:
        """Ask for 100 % and never raise: used on the way out.

        Returns whether lgpio accepted the request.
        """
        if not self._claimed:
            return False
        try:
            self._duty = None
            self.set_duty(FAN_MAX)
        except Exception as error:
            log.error("cannot set the fan to full speed: %s", error)
            return False
        return True

    def close(self) -> None:
        """Release the line and the chip."""
        if self._claimed:
            with contextlib.suppress(Exception):
                self._gpio.gpio_free(self._chip, self._config.pwm_gpio)
            self._claimed = False
        with contextlib.suppress(Exception):
            self._gpio.gpiochip_close(self._chip)


class MetricsWriter:
    """Writes the metrics file and logs a failure only when it starts or ends."""

    def __init__(self, config: Config):
        self._config = config
        self._failed = False

    def write(self, duty: float, temp: float) -> None:
        """Write the metrics if they are enabled; never raise."""
        if not self._config.node_exporter:
            return
        try:
            write_metrics(self._config.metrics_file, format_metrics(duty, temp, self._config))
        except OSError as error:
            if not self._failed:
                log.error("cannot write %s: %s", self._config.metrics_file, error)
            self._failed = True
        else:
            if self._failed:
                log.info("writing %s works again", self._config.metrics_file)
            self._failed = False


def use_writable_work_dir() -> None:
    """Point lgpio at a writable directory for its notification pipe.

    lgpio creates that pipe in LG_WD or else in the working directory. In a
    container with a read-only root this is "/", and lgpio then prints a
    warning at every start.
    """
    os.environ.setdefault("LG_WD", tempfile.gettempdir())


class StopRequest:
    """A request to stop that a signal handler can make.

    threading.Event does not do here: its set() takes a lock that wait() may
    hold at the moment the signal arrives, and the handler runs in the same
    thread, so it would wait for that lock forever. This class takes no lock:
    set() writes one byte to a pipe and wait() sleeps in select() on it.
    """

    def __init__(self) -> None:
        self.signum: int | None = None
        self._requested = False
        self._reader, self._writer = os.pipe()
        os.set_blocking(self._writer, False)

    def set(self, signum: int | None = None) -> None:
        """Request the stop; safe to call from a signal handler."""
        if self.signum is None:
            self.signum = signum
        self._requested = True
        with contextlib.suppress(OSError):
            os.write(self._writer, b"\0")

    def is_set(self) -> bool:
        """Return whether a stop was requested."""
        return self._requested

    def wait(self, timeout: float) -> bool:
        """Sleep until the stop is requested or the timeout ends; return is_set()."""
        if not self._requested:
            select.select([self._reader], [], [], timeout)
        return self._requested

    def close(self) -> None:
        """Close the pipe."""
        for descriptor in (self._reader, self._writer):
            with contextlib.suppress(OSError):
                os.close(descriptor)


def control_loop(config: Config, fan: Fan, stop: StopRequest) -> None:
    """Read the temperature and set the fan until stop is set."""
    metrics = MetricsWriter(config)
    fan_on = True
    # Whether the rotor may be standing still. True at start: the line was
    # high for a moment only, and nothing says that the fan ran before.
    standstill = True
    temp_failed = False
    first = True
    last_status = time.monotonic()
    while not stop.is_set():
        try:
            temp = read_temperature(config.temp_file)
        except (OSError, ValueError) as error:
            if not temp_failed:
                log.error("cannot read %s: %s; fan at 100 %%", config.temp_file, error)
            temp_failed = True
            temp, duty = math.nan, FAN_MAX
        else:
            if temp_failed:
                log.info("reading %s works again", config.temp_file)
            temp_failed = False
            duty = compute_duty(temp, config, fan_on)

        if standstill and FAN_OFF < duty < FAN_MAX and config.kick_time > 0:
            fan.set_duty(FAN_MAX)
            if stop.wait(config.kick_time):
                break
        was_on = fan_on
        fan.set_duty(duty)
        fan_on = duty > FAN_OFF
        standstill = not fan_on
        if temp_failed:
            pass
        elif first:
            # Without this line a start above min-temp would log nothing.
            log.info("first reading %.1f degrees: fan at %s %%", temp, format_duty(duty))
            first = False
        elif fan_on != was_on:
            log.info("fan %s at %.1f degrees", "on" if fan_on else "off", temp)
        if config.status_time > 0 and time.monotonic() - last_status >= config.status_time:
            last_status = time.monotonic()
            if temp_failed:
                log.info("status: temperature unreadable, fan at 100 %")
            else:
                log.info("status: %.1f degrees, fan at %s %%", temp, format_duty(duty))
        log.debug("fan speed: %s  temp: %.3f", format_duty(duty), temp)
        metrics.write(duty, temp)
        stop.wait(config.wait_time)


def run(config: Config, gpio: ModuleType | Any, stop: StopRequest) -> int:
    """Run the control loop; return the exit status.

    Whatever happens, 100 % is asked for before the line is released. The
    status is 1 after an error and when that request failed.
    """
    fan = Fan(gpio, config, chip_numbers())
    failed = False
    try:
        control_loop(config, fan, stop)
        if stop.signum is not None:
            log.info("received %s", signal.Signals(stop.signum).name)
    except Exception:
        log.exception("unexpected error; setting the fan to 100 %")
        failed = True
    finally:
        at_full_speed = fan.full_speed()
        # Let lgpio put the new level on the line before it is released.
        time.sleep(min(2 / config.pwm_freq, 0.5))
        fan.close()
    if not at_full_speed:
        log.error("stopped; the fan could not be set to 100 %")
        return 1
    log.info("stopped; fan at 100 %")
    return 1 if failed else 0


def describe(config: Config) -> str:
    """Return the settings as one log line."""
    return (
        f"min-temp={config.min_temp:g} max-temp={config.max_temp:g} "
        f"fan-low={config.fan_low:g} fan-high={config.fan_high:g} "
        f"wait-time={config.wait_time:g} pwm-gpio={config.pwm_gpio} "
        f"pwm-freq={config.pwm_freq:g} hysteresis={config.hysteresis:g} "
        f"kick-time={config.kick_time:g} status-time={config.status_time:g} "
        f"pull-up={'on' if config.pull_up else 'off'} "
        f"node-exporter={'on' if config.node_exporter else 'off'}"
    )


def main(argv: Sequence[str] | None = None, gpio: ModuleType | Any | None = None) -> int:
    """Entry point; returns the exit status."""
    config = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if config.verbose else logging.INFO,
        format="%(levelname)s %(message)s",
        stream=sys.stdout,
        force=True,
    )
    log.info("fan.py %s: %s", __version__, describe(config))

    stop = StopRequest()

    def request_stop(signum: int, _frame: object) -> None:
        # Nothing here may take a lock, so no logging: see StopRequest.
        stop.set(signum)

    # As PID 1 in a container the process gets no default action for SIGTERM,
    # so without a handler "podman stop" would end in SIGKILL.
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    if gpio is None:
        use_writable_work_dir()
        import lgpio

        gpio = lgpio
    try:
        return run(config, gpio, stop)
    except Exception as error:
        log.error("cannot control the fan: %s", error)
        return 1
    finally:
        stop.close()


if __name__ == "__main__":
    sys.exit(main())
