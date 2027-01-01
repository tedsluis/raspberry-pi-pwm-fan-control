# Changelog

## 2.1.1 — 2027-01-01

- The message at a start without a usable GPIO chip says what is wrong.
  Version 2.1.0 said `no GPIO chip with a known label (...) found` in all
  three cases:
  - no device in the container: `no GPIO device (/dev/gpiochip*) found; in
    a container pass it with --device=/dev/gpiochip0`;
  - a device that cannot be opened: `cannot open /dev/gpiochip0 (...);
    check the permissions on the device (with SELinux: the boolean
    container_use_devices)`;
  - a chip with another label: `no GPIO chip with a known label (...)
    found: chip 0 is '...'`, with the label that was found.
- No change to the control of the fan.

## 2.1.0 — 2027-01-01

The rest of what the review of 2.0.1 found: three changes of behaviour, and
the documentation.

### Changed behaviour

- **A GPIO chip with an unknown label is refused.** Version 2.0 fell back to
  chip 0 with a warning, whatever that chip was. The script now stops with
  `no GPIO chip with a known label (...) found; name the chip with
  --gpio-chip`. With `--gpio-chip` any chip is accepted, as before. Nothing
  changes on a Pi 4, 3 or 2 with a current kernel.
- **`Restart=always` in `raspberryfan.container`** instead of `on-failure`:
  after `podman stop` or a SIGTERM from elsewhere the script exits with
  status 0, and the fan control then stayed off. `systemctl stop` still
  keeps it stopped.
- **A status line every hour**, `status: 38.2 degrees, fan at 48.7 %`, as a
  sign of life: a fan that never stops logged nothing after its first
  reading. `--status-time` sets the interval, 0 disables it.

### Image

- The licence text is in `/usr/share/licenses/raspberry-pi-pwm-fan-control/`.
- The labels `org.opencontainers.image.version` and `.revision` name the
  version and the commit.
- pip is removed after the installation of lgpio.

### Documentation

- "Failing safe" in the README says that it is best effort and lists what it
  does not cover: the time before the script has the line, the fan itself, a
  script that hangs, other hardware.
- The advice to use 10 kHz for four-wire PC fans is gone; there is a warning
  about their 25 kHz specification and 5 V pull-ups instead.
- The image is for 64-bit ARM only and about 150 MB (the 159 MB below was
  the first build). `requirements.txt` fits CPython 3.12 on 64-bit only.
- The installation takes the Quadlet from the version tag; conditions for
  metrics and for running as another user than root.

## 2.0.2 — 2027-01-01

Fixes for what an independent review of version 2.0.1 found. Nothing changes
for a command line that worked, except the kick at start.

- **A stop could hang.** The handler for SIGTERM and SIGINT set a
  `threading.Event`, which takes a lock that the main loop may hold at that
  very moment; the process then hung until it was killed. The handler now
  takes no lock and does not log; `received SIGTERM` is logged by the main
  flow.
- **`--kick-time` now also applies to the first reading after the start.**
  Before, a start at a temperature that asks for less than 100 % went
  straight to that duty, because the kick only followed a "fan off" that
  the script itself had set. After an unreadable temperature there is no
  kick: the fan ran at 100 % in the meantime.
- A stop during the kick no longer sets the lower duty for a moment before
  the 100 % of the exit.
- With a `--max-temp` that is not a whole number of degrees above
  `--min-temp`, the duty at exactly `--max-temp` was below `--fan-high`
  (`--min-temp=40 --max-temp=40.4` gave `--fan-low`). It is `--fan-high` now.
- `stopped; fan at 100 %` was also logged when lgpio refused the 100 %. That
  now gives `stopped; the fan could not be set to 100 %` and exit status 1.
- The line `first reading ...` was missing when the temperature could not be
  read at the start and came back later. The duty in the log has at most one
  decimal (`55.7 %`, not `55.6667 %`).
- A GPIO chip whose label cannot be read is closed and skipped; its handle
  stayed open before.
- The temporary metrics file is created exclusively under an unpredictable
  name and gets its mode through the open file, so a link that another user
  puts in the metrics directory is not followed.

## 2.0.1 — 2026-12-31

- The first reading is logged with the fan speed that follows from it
  (`first reading 43.3 degrees: fan at 40 %`). Before, a start above
  `--min-temp` logged nothing, because only on and off transitions were
  logged.
- lgpio no longer prints `xCreatePipe: Can't set permissions ... Read-only
  file system` at every start in a container with a read-only root: the
  script sets `LG_WD` to the temporary directory unless it is already set.

## 2.0.0 — 2026-12-31

Version 2 makes the project work again on a current system (tested on a
Raspberry Pi 4B with Fedora 45, aarch64) and makes it fail safe. The
measurements behind the choices are in `docs/measurements.md`.

### Changed behaviour

- **The fan runs whenever the script does not control it.** On a stop
  (SIGTERM, SIGINT), on an error and when the temperature cannot be read the
  script sets 100 %. Version 1 set `--fan-low` on Ctrl-C and did nothing in
  the other cases.
- **The internal pull-up of the control line is enabled**, so that a released
  line means "fan on", also after SIGKILL. `--no-pull-up` switches this off.
- **Hysteresis of 2 °C by default**: a running fan stops only below
  `--min-temp` minus 2. `--hysteresis=0` gives the old behaviour.
- At start the fan runs at 100 % until the first reading, instead of
  `--fan-low`.
- The PWM signal is set only when the duty changes.
- Options are validated; an invalid value ends with exit status 2 and a
  message. `--min-temp`, `--max-temp`, `--fan-low`, `--fan-high`,
  `--wait-time` and `--pwm-freq` now also accept decimals.
- The output goes through `logging`: one line with the settings at start,
  a line when the fan switches on or off, and every reading with
  `--verbose`. The format of the lines changed.
- The metrics file is replaced atomically and has `# HELP` and `# TYPE`
  lines. The metric names and the path are unchanged; the temperature at
  start is now the real one.
- The help text gave 70 as the default of `--max-temp`; it is and was 60.

### Added

- `--hysteresis`, `--kick-time`, `--gpio-chip`, `--no-pull-up`,
  `--temp-file`, `--metrics-file` and `--version`.
- The GPIO chip is found by its label instead of always using chip 0.
- `raspberryfan.container`, a Quadlet unit: no dependency on the network,
  read-only root file system, no capabilities, only the GPIO device.
- Tests (pytest, with a fake lgpio module), linting (ruff), a CI workflow
  that publishes the image to GHCR on a version tag, and a Renovate
  configuration.
- `docs/` with the analysis, the decisions and the measurements.

### Packaging

- `Containerfile` on `python:3.12-slim` with the lgpio 0.2.2.0 wheel, both
  pinned: 159 MB instead of 926 MB, aarch64 instead of 32-bit Fedora 36.
  `Dockerfile` is a symlink to it.
- The command `/usr/bin/python3 /src/fan.py …` of version 1 still works in
  the new image.

### Removed

- `raspberryfan.service`; use `raspberryfan.container`.
- The gpiod tools and the rgpio module in the image; `fan.py` never used
  them.

### Recommended settings for the official Raspberry Pi 4 Case Fan

`--pwm-freq=100 --fan-low=40`. The default frequency stays 10000 Hz for
compatibility, but at that frequency the script uses a quarter of a CPU core
and this fan does not cool below about 40 % duty.

## 1.x — 2021 and 2022

The original version: `fan.py` with getopt, a Fedora-based image that built
lg from source, and a systemd unit.
