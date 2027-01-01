"""Tests for fan.py. No hardware: lgpio and the temperature file are faked."""

from __future__ import annotations

import math
import os
import signal
import tempfile
from pathlib import Path

import pytest

import fan

OLD_README_ARGS = ["--verbose"]
OLD_UNIT_ARGS = [
    "--node-exporter",
    "--min-temp=40",
    "--max-temp=70",
    "--fan-low=20",
    "--fan-high=100",
    "--wait-time=10",
    "--pwm-gpio=18",
    "--pwm-freq=10000",
]


class FakeError(Exception):
    """Stands in for lgpio.error."""


class FakeLgpio:
    """Records what fan.py asks of lgpio."""

    SET_PULL_UP = 32
    error = FakeError

    def __init__(self, labels=None, fail_pwm_at=None):
        self.labels = labels if labels is not None else {0: "pinctrl-bcm2711"}
        self.fail_pwm_at = fail_pwm_at
        self.calls = []
        self.open_handles = {}
        self.claimed = None

    def gpiochip_open(self, number):
        if number not in self.labels:
            raise FakeError("can not open gpiochip")
        handle = 100 + number
        self.open_handles[handle] = number
        self.calls.append(("open", number))
        return handle

    def gpio_get_chip_info(self, handle):
        return [
            0,
            58,
            f"gpiochip{self.open_handles[handle]}",
            self.labels[self.open_handles[handle]],
        ]

    def gpiochip_close(self, handle):
        self.calls.append(("close", self.open_handles.pop(handle)))

    def gpio_claim_output(self, handle, gpio, level=0, flags=0):
        self.claimed = (self.open_handles[handle], gpio, level, flags)
        self.calls.append(("claim", gpio, level, flags))

    def tx_pwm(self, handle, gpio, freq, duty, pulse_offset=0, pulse_cycles=0):
        if self.fail_pwm_at is not None and len(self.duties) >= self.fail_pwm_at:
            self.fail_pwm_at = None
            raise FakeError("bad PWM")
        self.calls.append(("pwm", gpio, freq, duty))
        return 0

    def gpio_free(self, handle, gpio):
        self.calls.append(("free", gpio))

    @property
    def duties(self):
        return [call[3] for call in self.calls if call[0] == "pwm"]


class Temperatures:
    """A temperature file that changes on every loop and then stops the loop."""

    def __init__(self, tmp_path, stop, values):
        self.path = tmp_path / "temp"
        self.stop = stop
        self.values = list(values)
        self.real_wait = stop.wait
        stop.wait = self.wait
        self.waits = []
        self.next()

    def next(self):
        value = self.values.pop(0)
        if value is None:
            self.path.unlink(missing_ok=True)
        elif isinstance(value, str):
            self.path.write_text(value)
        else:
            self.path.write_text(f"{round(value * 1000)}\n")

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if self.kick(timeout):
            return False
        if self.values:
            self.next()
        else:
            self.stop.set()
        return self.stop.is_set()

    def kick(self, timeout):
        return timeout == self.kick_time

    kick_time = -1.0


def run_loop(tmp_path, values, args=(), gpio=None, kick_time=None):
    """Run the control loop over a list of temperatures; return (status, gpio, temps)."""
    gpio = gpio or FakeLgpio()
    stop = fan.StopRequest()
    temps = Temperatures(tmp_path, stop, values)
    if kick_time is not None:
        temps.kick_time = kick_time
    config = fan.parse_args(["--temp-file", str(temps.path), *args])
    status = fan.run(config, gpio, stop)
    return status, gpio, temps


@pytest.fixture(autouse=True)
def _one_chip(monkeypatch):
    monkeypatch.setattr(fan, "real_chip_numbers", fan.chip_numbers, raising=False)
    monkeypatch.setattr(fan, "chip_numbers", lambda: [0])
    monkeypatch.setattr(fan.time, "sleep", lambda _seconds: None)


# --- options -----------------------------------------------------------------


def test_defaults_match_version_1():
    config = fan.parse_args([])
    assert (config.min_temp, config.max_temp) == (40, 60)
    assert (config.fan_low, config.fan_high) == (20, 100)
    assert (config.wait_time, config.pwm_gpio, config.pwm_freq) == (1, 18, 10000)
    assert not config.node_exporter
    assert not config.verbose
    assert config.metrics_file == "/var/lib/node_exporter/fan-metrics.prom"


def test_old_readme_command_line():
    assert fan.parse_args(OLD_README_ARGS).verbose


def test_old_unit_command_line():
    config = fan.parse_args(OLD_UNIT_ARGS)
    assert config.node_exporter
    assert (config.min_temp, config.max_temp, config.wait_time) == (40, 70, 10)


def test_short_and_separate_forms():
    config = fan.parse_args(["-v", "--min-temp", "35", "--max-temp", "55"])
    assert config.verbose
    assert (config.min_temp, config.max_temp) == (35, 55)


def test_help_names_the_real_default(capsys):
    with pytest.raises(SystemExit) as info:
        fan.parse_args(["--help"])
    assert info.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    assert "--fan-high; above it the fan runs at 100 % (default: 60)" in text


@pytest.mark.parametrize(
    "args",
    [
        ["--min-temp=60", "--max-temp=60"],
        ["--min-temp=70", "--max-temp=60"],
        ["--fan-low=-1"],
        ["--fan-high=101"],
        ["--fan-low=80", "--fan-high=50"],
        ["--wait-time=0"],
        ["--pwm-freq=0"],
        ["--pwm-freq=10001"],
        ["--pwm-gpio=-1"],
        ["--gpio-chip=-1"],
        ["--hysteresis=-1"],
        ["--kick-time=-1"],
        ["--status-time=-1"],
        ["--min-temp=nan"],
        ["--min-temp=warm"],
        ["--unknown"],
    ],
)
def test_invalid_options_exit_with_status_2(args, capsys):
    with pytest.raises(SystemExit) as info:
        fan.parse_args(args)
    assert info.value.code == 2
    assert capsys.readouterr().err


# --- control curve -----------------------------------------------------------


@pytest.mark.parametrize(
    ("temp", "duty"),
    [
        (20.0, 0),
        (39.9, 0),
        (40.0, 20),
        (40.4, 20),
        (45.0, 40),
        (50.0, 60),
        (59.6, 100),
        (60.0, 100),
        (60.1, 100),
        (90.0, 100),
    ],
)
def test_curve_without_running_fan(temp, duty):
    assert fan.compute_duty(temp, fan.Config(), fan_on=False) == pytest.approx(duty)


def test_curve_above_max_is_100_even_with_lower_fan_high():
    config = fan.Config(fan_high=80)
    assert fan.compute_duty(60.0, config, fan_on=True) == pytest.approx(80)
    assert fan.compute_duty(60.1, config, fan_on=True) == 100


def test_curve_is_monotonic():
    config = fan.Config(min_temp=40, max_temp=70, fan_low=40, fan_high=100)
    duties = [fan.compute_duty(temp / 10, config, fan_on=False) for temp in range(300, 800)]
    assert duties == sorted(duties)
    assert set(duties) >= {0, 40, 100}
    assert all(duty == 0 or duty >= 40 for duty in duties)


def test_hysteresis_keeps_a_running_fan_at_fan_low():
    config = fan.Config(hysteresis=2)
    assert fan.compute_duty(39.0, config, fan_on=True) == 20
    assert fan.compute_duty(38.0, config, fan_on=True) == 20
    assert fan.compute_duty(37.9, config, fan_on=True) == 0
    assert fan.compute_duty(39.0, config, fan_on=False) == 0


def test_zero_hysteresis_is_the_old_behaviour():
    config = fan.Config(hysteresis=0)
    assert fan.compute_duty(39.9, config, fan_on=True) == 0


def test_loop_does_not_toggle_around_min_temp(tmp_path):
    values = [40.4, 39.5, 40.2, 39.5, 40.2, 39.5, 37.5, 39.5, 40.0]
    _, gpio, _ = run_loop(tmp_path, values)
    # start at 100, on at 20 while hovering, off below 38, off until 40 again.
    assert gpio.duties == [100, 20, 0, 20, 100]


# --- temperature -------------------------------------------------------------


def test_read_temperature(tmp_path):
    path = tmp_path / "temp"
    path.write_text("45764\n")
    assert fan.read_temperature(str(path)) == pytest.approx(45.764)


@pytest.mark.parametrize("content", ["", "warm\n", "999999\n", "-90000\n"])
def test_read_temperature_rejects_nonsense(tmp_path, content):
    path = tmp_path / "temp"
    path.write_text(content)
    with pytest.raises(ValueError, match=r".*"):
        fan.read_temperature(str(path))


def test_unreadable_temperature_means_full_speed(tmp_path, caplog):
    caplog.set_level("INFO")
    status, gpio, _ = run_loop(tmp_path, [30, None, "garbage", 30])
    assert status == 0
    # 100 at start, off at 30, 100 while unreadable (set once), off again, 100 on exit.
    assert gpio.duties == [100, 0, 100, 0, 100]
    assert sum("cannot read" in record.message for record in caplog.records) == 1
    assert any("works again" in record.message for record in caplog.records)


# --- GPIO --------------------------------------------------------------------


def test_line_is_claimed_high_with_pull_up(tmp_path):
    _, gpio, _ = run_loop(tmp_path, [30])
    assert gpio.claimed == (0, 18, 1, FakeLgpio.SET_PULL_UP)


def test_no_pull_up_option(tmp_path):
    _, gpio, _ = run_loop(tmp_path, [30], args=["--no-pull-up"])
    assert gpio.claimed == (0, 18, 1, 0)


def test_pwm_is_set_only_on_change(tmp_path):
    _, gpio, _ = run_loop(tmp_path, [50, 50.2, 49.8, 50, 50.4], args=["--pwm-freq=100"])
    assert gpio.duties == [100, 60, 100]
    assert {call[2] for call in gpio.calls if call[0] == "pwm"} == {100}


def test_chip_is_found_by_label(tmp_path, monkeypatch):
    monkeypatch.setattr(fan, "chip_numbers", lambda: [0, 1, 4])
    gpio = FakeLgpio(labels={0: "raspberrypi-exp-gpio", 4: "pinctrl-bcm2711"})
    run_loop(tmp_path, [30], gpio=gpio)
    assert gpio.claimed[0] == 4
    assert ("close", 0) in gpio.calls


def test_chip_with_an_unknown_label_is_refused(tmp_path, capsys):
    temp = tmp_path / "temp"
    temp.write_text("30000\n")
    gpio = FakeLgpio(labels={0: "some-other-chip"})
    assert fan.main(["--temp-file", str(temp)], gpio=gpio) == 1
    assert gpio.claimed is None
    assert gpio.open_handles == {}
    out = capsys.readouterr().out
    assert "no GPIO chip with a known label" in out
    assert "chip 0 is 'some-other-chip'" in out
    assert "--gpio-chip" in out


def test_no_gpio_device_is_reported_as_such(capsys, monkeypatch):
    monkeypatch.setattr(fan, "chip_numbers", lambda: [])
    assert fan.main([], gpio=FakeLgpio()) == 1
    out = capsys.readouterr().out
    assert "cannot control the fan: no GPIO device (/dev/gpiochip*) found" in out
    assert "--device=/dev/gpiochip0" in out
    assert "known label" not in out


def test_chip_that_cannot_be_opened_is_reported_as_such(capsys, monkeypatch):
    monkeypatch.setattr(fan, "chip_numbers", lambda: [0])
    assert fan.main([], gpio=FakeLgpio(labels={})) == 1
    out = capsys.readouterr().out
    assert "cannot open /dev/gpiochip0 (can not open gpiochip)" in out
    assert "container_use_devices" in out
    assert "known label" not in out


def test_unknown_and_unopened_chips_are_both_reported(capsys, monkeypatch):
    monkeypatch.setattr(fan, "chip_numbers", lambda: [0, 1])
    gpio = FakeLgpio(labels={1: "raspberrypi-exp-gpio"})
    assert fan.main([], gpio=gpio) == 1
    out = capsys.readouterr().out
    assert "chip 1 is 'raspberrypi-exp-gpio'" in out
    assert "cannot open /dev/gpiochip0" in out
    assert gpio.open_handles == {}


def test_chip_without_a_label_is_reported(capsys, monkeypatch):
    monkeypatch.setattr(fan, "chip_numbers", lambda: [0])
    gpio = FakeLgpio(labels={0: "broken"})

    def info(handle):
        raise FakeError("no chip info")

    gpio.gpio_get_chip_info = info
    assert fan.main([], gpio=gpio) == 1
    assert "chip 0 has no label" in capsys.readouterr().out


def test_chip_with_an_unknown_label_can_be_forced(tmp_path):
    gpio = FakeLgpio(labels={0: "some-other-chip"})
    run_loop(tmp_path, [30], args=["--gpio-chip=0"], gpio=gpio)
    assert gpio.claimed[0] == 0


def test_chip_can_be_forced(tmp_path):
    gpio = FakeLgpio(labels={0: "pinctrl-bcm2711", 3: "anything"})
    run_loop(tmp_path, [30], args=["--gpio-chip=3"], gpio=gpio)
    assert gpio.claimed[0] == 3


def test_chip_numbers(tmp_path):
    for name in ("gpiochip0", "gpiochip10", "gpiochip2", "gpiochipX"):
        (tmp_path / name).touch()
    assert fan.real_chip_numbers(str(tmp_path / "gpiochip*")) == [0, 2, 10]


def test_kick_start_from_standstill(tmp_path):
    _, gpio, temps = run_loop(
        tmp_path, [30, 40.2, 42, 30, 40.2], args=["--kick-time=0.5"], kick_time=0.5
    )
    # start 100, off, kick 100 then 20, 28, off, kick 100 then 20, exit 100.
    assert gpio.duties == [100, 0, 100, 20, 28, 0, 100, 20, 100]
    assert temps.waits.count(0.5) == 2


def test_no_kick_by_default(tmp_path):
    _, gpio, _ = run_loop(tmp_path, [30, 40.2])
    assert gpio.duties == [100, 0, 20, 100]


# --- failing safe ------------------------------------------------------------


def test_stop_sets_full_speed_and_releases(tmp_path):
    status, gpio, _ = run_loop(tmp_path, [45])
    assert status == 0
    assert gpio.duties[-1] == 100
    assert gpio.calls[-2:] == [("free", 18), ("close", 0)]


def test_gpio_error_in_the_loop_sets_full_speed_and_fails(tmp_path, caplog):
    gpio = FakeLgpio(fail_pwm_at=1)
    status, gpio, _ = run_loop(tmp_path, [45, 46], gpio=gpio)
    assert status == 1
    assert gpio.duties == [100, 100]
    assert gpio.calls[-2:] == [("free", 18), ("close", 0)]
    assert any("unexpected error" in record.message for record in caplog.records)


def test_full_speed_never_raises(tmp_path, caplog):
    gpio = FakeLgpio()
    config = fan.parse_args([])
    device = fan.Fan(gpio, config, [0])
    gpio.fail_pwm_at = 0
    device.full_speed()
    device.close()
    device.full_speed()
    assert any("cannot set the fan" in record.message for record in caplog.records)


def test_claim_failure_closes_the_chip():
    gpio = FakeLgpio()

    def busy(*_args):
        raise FakeError("GPIO busy")

    gpio.gpio_claim_output = busy
    with pytest.raises(FakeError):
        fan.Fan(gpio, fan.parse_args([]), [0])
    assert gpio.calls[-1] == ("close", 0)


def test_main_reports_a_gpio_failure(capsys):
    gpio = FakeLgpio(labels={})
    assert fan.main([], gpio=gpio) == 1
    assert "cannot control the fan" in capsys.readouterr().out


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_signal_stops_cleanly_at_full_speed(tmp_path, signum, capsys):
    path = tmp_path / "temp"
    path.write_text("45000\n")
    gpio = FakeLgpio()
    real_pwm = gpio.tx_pwm

    def pwm_then_signal(handle, line, freq, duty, *rest):
        result = real_pwm(handle, line, freq, duty, *rest)
        if duty == 40:
            os.kill(os.getpid(), signum)
        return result

    gpio.tx_pwm = pwm_then_signal
    old = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGINT)}
    try:
        status = fan.main(["--temp-file", str(path), "--wait-time=30"], gpio=gpio)
    finally:
        for number, handler in old.items():
            signal.signal(number, handler)
    assert status == 0
    assert gpio.duties == [100, 40, 100]
    assert gpio.calls[-2:] == [("free", 18), ("close", 0)]
    assert f"received {signum.name}" in capsys.readouterr().out


# --- metrics -----------------------------------------------------------------


def test_metrics_keep_their_names_and_have_help_and_type():
    text = fan.format_metrics(68.0, 52.095, fan.Config(wait_time=10))
    samples = [line for line in text.splitlines() if not line.startswith("#")]
    assert samples == [
        "raspberry_fan_speed 68",
        "raspberry_fan_temp 52.095",
        "raspberry_fan_min_temp 40",
        "raspberry_fan_max_temp 60",
        "raspberry_fan_fan_low 20",
        "raspberry_fan_fan_high 100",
        "raspberry_fan_wait_time 10",
        "raspberry_fan_pwm_gpio 18",
        "raspberry_fan_freq 10000",
    ]
    assert text.count("# HELP ") == 9
    assert text.count("# TYPE ") == 9
    assert text.endswith("\n")


def test_metrics_with_unknown_temperature():
    assert "raspberry_fan_temp NaN\n" in fan.format_metrics(100, math.nan, fan.Config())


def test_metrics_are_replaced_atomically(tmp_path, monkeypatch):
    target = tmp_path / "fan-metrics.prom"
    target.write_text("old\n")
    seen = []
    real_replace = os.replace

    def spy(source, destination):
        staged = Path(source)
        seen.append((staged.name, target.read_text(), staged.read_text()))
        real_replace(source, destination)

    monkeypatch.setattr(fan.os, "replace", spy)
    fan.write_metrics(str(target), "new\n")
    name, old_content, new_content = seen[0]
    assert not name.endswith(".prom")
    assert (old_content, new_content) == ("old\n", "new\n")
    assert target.read_text() == "new\n"
    assert [entry.name for entry in tmp_path.iterdir()] == ["fan-metrics.prom"]
    assert target.stat().st_mode & 0o777 == 0o644


def test_metrics_written_by_the_loop_have_the_real_temperature(tmp_path):
    target = tmp_path / "metrics" / "fan-metrics.prom"
    target.parent.mkdir()
    run_loop(tmp_path, [45], args=["--node-exporter", "--metrics-file", str(target)])
    text = target.read_text()
    assert "raspberry_fan_temp 45\n" in text
    assert "raspberry_fan_speed 40\n" in text


def test_metrics_failure_does_not_stop_the_fan(tmp_path, caplog):
    target = tmp_path / "missing" / "fan-metrics.prom"
    args = ["--node-exporter", "--metrics-file", str(target)]
    stop = fan.StopRequest()
    temps = Temperatures(tmp_path, stop, [45, 50, 50, 55])
    real_next = temps.next

    def next_and_repair():
        real_next()
        if len(temps.values) == 1:
            target.parent.mkdir()

    temps.next = next_and_repair
    gpio = FakeLgpio()
    status = fan.run(fan.parse_args(["--temp-file", str(temps.path), *args]), gpio, stop)
    assert status == 0
    assert gpio.duties == [100, 40, 60, 80, 100]
    assert sum("cannot write" in record.message for record in caplog.records) == 1
    assert target.exists()
    assert list(target.parent.iterdir()) == [target]


def test_no_metrics_without_the_option(tmp_path):
    target = tmp_path / "fan-metrics.prom"
    run_loop(tmp_path, [45], args=["--metrics-file", str(target)])
    assert not target.exists()


# --- logging -----------------------------------------------------------------


def test_verbose_logs_every_reading(tmp_path, capsys):
    path = tmp_path / "temp"
    path.write_text("45000\n")
    gpio = FakeLgpio()
    real_pwm = gpio.tx_pwm

    def pwm_then_stop(handle, line, freq, duty, *rest):
        if duty == 40:
            os.kill(os.getpid(), signal.SIGTERM)
        return real_pwm(handle, line, freq, duty, *rest)

    gpio.tx_pwm = pwm_then_stop
    old = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
    try:
        fan.main(["--verbose", "--temp-file", str(path)], gpio=gpio)
    finally:
        signal.signal(signal.SIGTERM, old[0])
        signal.signal(signal.SIGINT, old[1])
    out = capsys.readouterr().out
    assert "fan speed: 40  temp: 45.000" in out
    assert "min-temp=40 max-temp=60" in out


def test_first_reading_is_logged_with_the_duty(tmp_path, caplog):
    caplog.set_level("INFO")
    run_loop(tmp_path, [45, 45])
    messages = [record.message for record in caplog.records]
    assert sum("first reading 45.0 degrees: fan at 40 %" in m for m in messages) == 1
    assert not any(m.startswith("fan on at") for m in messages)


def test_transitions_after_the_first_reading_are_logged(tmp_path, caplog):
    caplog.set_level("INFO")
    run_loop(tmp_path, [30, 45, 30])
    messages = [record.message for record in caplog.records]
    assert any("first reading 30.0 degrees: fan at 0 %" in m for m in messages)
    assert any(m == "fan on at 45.0 degrees" for m in messages)
    assert any(m == "fan off at 30.0 degrees" for m in messages)


def test_work_dir_for_lgpio_is_set_but_not_overridden(monkeypatch):
    monkeypatch.delenv("LG_WD", raising=False)
    fan.use_writable_work_dir()
    assert os.environ["LG_WD"] == tempfile.gettempdir()
    monkeypatch.setenv("LG_WD", "/somewhere")
    fan.use_writable_work_dir()
    assert os.environ["LG_WD"] == "/somewhere"


# --- found by the review of 2027-01-01 ---------------------------------------

ALWAYS_ON = ["--min-temp=30", "--fan-low=30", "--wait-time=5", "--kick-time=2", "--pwm-freq=100"]


def test_fractional_max_temp_reaches_fan_high():
    config = fan.Config(min_temp=40, max_temp=40.4, fan_low=20, fan_high=80)
    assert fan.compute_duty(40.4, config, fan_on=True) == 80
    assert fan.compute_duty(40.401, config, fan_on=True) == 100


def test_kick_at_the_first_reading(tmp_path):
    _, gpio, temps = run_loop(tmp_path, [30], args=ALWAYS_ON, kick_time=2)
    # 100 from the claim, held for the kick, then 30; 100 on exit.
    assert gpio.duties == [100, 30, 100]
    assert temps.waits == [2, 5]


def test_no_kick_when_the_first_reading_asks_for_full_speed_or_off(tmp_path):
    _, _, temps = run_loop(tmp_path, [70, 20], args=ALWAYS_ON, kick_time=2)
    assert 2 not in temps.waits


def test_no_kick_after_an_unreadable_temperature(tmp_path):
    _, gpio, temps = run_loop(tmp_path, [30, None, 30], args=ALWAYS_ON, kick_time=2)
    # The fan ran at 100 % while the temperature was unreadable.
    assert gpio.duties == [100, 30, 100, 30, 100]
    assert temps.waits.count(2) == 1


def test_stop_during_the_kick_sets_no_lower_duty(tmp_path):
    stop = fan.StopRequest()
    temps = Temperatures(tmp_path, stop, [30])

    def stop_in_the_kick(timeout):
        assert timeout == 2
        stop.set()
        return True

    stop.wait = stop_in_the_kick
    gpio = FakeLgpio()
    config = fan.parse_args(["--temp-file", str(temps.path), *ALWAYS_ON])
    assert fan.run(config, gpio, stop) == 0
    assert gpio.duties == [100, 100]


def test_stop_request_takes_no_lock_in_the_signal_handler():
    # With threading.Event a signal that arrives while wait() holds its lock
    # blocks for ever. Here the handler runs while wait() is in select().
    stop = fan.StopRequest()
    old = signal.signal(signal.SIGALRM, lambda signum, _frame: stop.set(signum))
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.05)
        assert stop.wait(30) is True
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
        stop.close()
    assert stop.signum == signal.SIGALRM
    assert stop.is_set()


def test_stop_request_wait_times_out_and_survives_many_signals():
    stop = fan.StopRequest()
    assert stop.wait(0.01) is False
    for _ in range(100_000):  # more than the pipe holds
        stop.set(signal.SIGTERM)
    stop.set(signal.SIGINT)
    assert stop.signum == signal.SIGTERM
    assert stop.wait(30) is True
    stop.close()
    stop.close()


def test_chip_that_cannot_be_identified_is_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(fan, "chip_numbers", lambda: [0, 4])
    gpio = FakeLgpio(labels={0: "broken", 4: "pinctrl-bcm2711"})
    real_info = gpio.gpio_get_chip_info

    def info(handle):
        if handle == 100:
            raise FakeError("no chip info")
        return real_info(handle)

    gpio.gpio_get_chip_info = info
    run_loop(tmp_path, [30], gpio=gpio)
    assert gpio.claimed[0] == 4
    assert ("close", 0) in gpio.calls
    assert gpio.open_handles == {}


def test_first_reading_is_logged_after_a_failed_start(tmp_path, caplog):
    caplog.set_level("INFO")
    run_loop(tmp_path, [None, 45, 45])
    messages = [record.message for record in caplog.records]
    assert sum("first reading 45.0 degrees: fan at 40 %" in m for m in messages) == 1


def test_duty_in_the_log_has_at_most_one_decimal(tmp_path, caplog):
    caplog.set_level("INFO")
    run_loop(tmp_path, [41], args=["--min-temp=30", "--fan-low=30"])
    assert any("fan at 55.7 %" in record.message for record in caplog.records)


def test_failed_full_speed_on_stop_is_reported(tmp_path, caplog):
    gpio = FakeLgpio(fail_pwm_at=2)
    status, gpio, _ = run_loop(tmp_path, [45], gpio=gpio)
    assert status == 1
    messages = [record.message for record in caplog.records]
    assert "stopped; the fan could not be set to 100 %" in messages
    assert "stopped; fan at 100 %" not in messages
    assert gpio.calls[-2:] == [("free", 18), ("close", 0)]


def test_metrics_do_not_follow_a_planted_link(tmp_path):
    target = tmp_path / "fan-metrics.prom"
    victim = tmp_path / "victim"
    victim.write_text("untouched\n")
    # The name that 2.0.1 used for its temporary file.
    planted = tmp_path / f".fan-metrics.prom.{os.getpid()}.tmp"
    planted.symlink_to(victim)
    fan.write_metrics(str(target), "new\n")
    assert victim.read_text() == "untouched\n"
    assert target.read_text() == "new\n"
    assert not target.is_symlink()


def test_metrics_file_without_a_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fan.write_metrics("fan-metrics.prom", "new\n")
    assert [entry.name for entry in tmp_path.iterdir()] == ["fan-metrics.prom"]


def clock(monkeypatch, step):
    """Make every call of time.monotonic() advance the time by step seconds."""
    now = iter(range(0, 10**9, step))
    monkeypatch.setattr(fan.time, "monotonic", lambda: next(now))


def test_status_line_as_a_sign_of_life(tmp_path, caplog, monkeypatch):
    caplog.set_level("INFO")
    clock(monkeypatch, 1000)
    run_loop(tmp_path, [41, 41, 41, 41, None, None, None, None, None])
    messages = [record.message for record in caplog.records]
    assert "status: 41.0 degrees, fan at 24 %" in messages
    assert "status: temperature unreadable, fan at 100 %" in messages
    assert sum(m.startswith("status:") for m in messages) < 5


def test_no_status_line_with_status_time_0(tmp_path, caplog, monkeypatch):
    caplog.set_level("INFO")
    clock(monkeypatch, 1000)
    run_loop(tmp_path, [41] * 8, args=["--status-time=0"])
    assert not any(record.message.startswith("status:") for record in caplog.records)
