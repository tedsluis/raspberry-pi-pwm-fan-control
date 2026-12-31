# Analysis (phase 0)

Date: 2026-12-30. Read-only: nothing was changed on the Pi. Everything below
was read from the repository, read from the Pi over ssh, or tried in a
throw-away container on the workstation.

## 1. Repository

Files: `fan.py` (137 lines), `Dockerfile`, `raspberryfan.service`,
`README.md`, `LICENSE` (GPL-3.0) and three pictures in `images/`. No tests, no
CI. History: 22 commits, January 2021 to May 2022. The last functional change
(3113aa7, a contribution) pinned the base image to `fedora:36-armhfp` and lg
to commit `37b1afc`.

### Findings confirmed by reading the code

| # | Finding | Where |
|---|---|---|
| 1 | Base image `fedora:36-armhfp`: 32-bit, end of life | `Dockerfile:1` |
| 2 | lg built from a commit of 2021, `.so` files copied by hand | `Dockerfile:6-14` |
| 3 | Chip 0 hard-coded in the script and in the unit | `fan.py:122`, `raspberryfan.service:15` |
| 4 | Only `KeyboardInterrupt` handled; exit sets `FAN_LOW`, not a safe state | `fan.py:131-132` |
| 5 | No hysteresis around `MIN_TEMP` | `fan.py:104-105` |
| 6 | Temperature read with `os.popen('cat …')` from a fixed path | `fan.py:68` |
| 7 | `opt in ("--min-temp")` is a substring test; no validation; help says 70 for `--max-temp`, code uses 60 | `fan.py:32-52` |
| 8 | Metrics file overwritten in place; `MIN_TEMP` written as the temperature at start | `fan.py:83-97`, `fan.py:124` |
| 9 | `tx_pwm` called every cycle | `fan.py:74` |
| 10 | Image contains `python2`, `swig`, `wget`, `unzip`; README says 926 MB | `Dockerfile:4`, `README.md:71` |
| 11 | Two restart managers, waits for the network, needs `localhost/gpio` | `raspberryfan.service` |
| 12 | Unit uses `--max-temp=70 --wait-time=10`, script defaults are 60 and 1 | `raspberryfan.service:21-24` |
| 13 | `/var/lib/node-exporter` versus `/var/lib/node_exporter`; Fedora 32/33 | `README.md:7,114,128` |

### Additional findings

- **A1.** `MIN_TEMP == MAX_TEMP` divides by zero (`fan.py:113`). `MIN_TEMP >
  MAX_TEMP`, a duty above 100 or a frequency above 10000 are passed on
  unchecked.
- **A2.** The GPIO handle is never closed and the line is never freed.
- **A3.** The README says the PWM signal is "hardware controlled" on GPIO
  12/13/18/19. The script does not use the hardware PWM: `tx_pwm` is timed in
  software and works on any line.
- **A4.** The README describes the official fan and at the same time uses
  10 kHz "for Noctua PWM control" (`fan.py:14`). No source says the official
  Case Fan is meant for 10 kHz.
- **A5.** The Python module search path depends on copying `liblgpio.so.1`
  into `/usr/lib` or `/usr/lib64`; nothing checks that `import lgpio` works at
  build time.
- **A6.** The metrics have no `# HELP` and `# TYPE` lines, and the separator
  is two spaces (a side effect of `print('name ', value)`). Prometheus accepts
  that.
- **A7.** The unit mounts the metrics directory with `:z`, which relabels the
  whole directory as shared container content.
- **A8.** README typo: `[fan.py]9https://…` (line 62).

## 2. The target Pi

| Item | Value | How read |
|---|---|---|
| Model | Raspberry Pi 4 Model B Rev 1.4, 8 GB | `/proc/device-tree/model`, `free` |
| OS | Fedora Linux 45 (Server Edition), aarch64 | `/etc/os-release` |
| Kernel | 7.3.11-300.fc45.aarch64 | `uname -a` |
| Python on the host | 3.15.3 | `python3 --version` |
| Podman | 6.2.1 | `rpm -q podman` |
| SELinux | Enforcing; `container_use_devices` on | `getenforce`, `getsebool` |
| firewalld | active | `systemctl is-active` |
| Boot | Pi firmware → U-Boot → EFI; firmware device tree with `dtoverlay=upstream-pi4` | `config.txt`, `/sys/firmware` |
| Boot time | 30 s to `multi-user.target` | `systemd-analyze` |
| Containers | `ultrafeeder`, `ultrafeeder-rx2`, `piaware`, `piaware-rx2`, all healthy; rootful Quadlets managed by Materia | `podman ps`, `/etc/containers/systemd` |

### GPIO

| Device | Label | Lines |
|---|---|---|
| `/dev/gpiochip0` | `pinctrl-bcm2711` | 58 (the header pins) |
| `/dev/gpiochip1` | `raspberrypi-exp-gpio` | 8 (firmware expander) |

- Both devices are `root:root`, mode `0600`, SELinux type `gpio_device_t`.
- Line 18 is named `GPIO18`, has no consumer and is an input; the pin is not
  muxed to any function (`pinmux-pins`: `MUX UNCLAIMED`, `GPIO UNCLAIMED`).
- Lines 14 and 15 are muxed to the mini UART (`fe215040.serial`), because
  `config.txt` has `enable_uart=1`. That rules out GPIO 14, the default for
  this fan on Raspberry Pi OS.
- `gpiodetect` and `gpioinfo` are not installed. The information above was
  read with the chip-info and line-info ioctls and from debugfs; nothing was
  installed.
- Kernel log: `pinctrl-bcm2835 fe200000.gpio: GPIO_OUT persistence: no`. A
  line that is released returns to being an input.
- `/sys/class/gpio` does not exist (`CONFIG_GPIO_SYSFS` is not set).

### Cooling and temperature

- One thermal zone, `thermal_zone0` (`cpu-thermal`), with one trip point at
  90 °C. The path used by `fan.py` exists.
- No fan control is present: no fan or node-exporter unit, no fan node in the
  device tree, `gpio-fan` and `pwm-fan` are modules that are not loaded. The
  only cooling device is the PCIe link speed.
- The host check of the PiAware repository reports a temperature of 80 °C or
  more and any failed systemd unit through ntfy. A failed fan unit will
  therefore raise an alert, which is what we want in production and something
  to keep in mind during tests.

### Baseline without a fan

Sampled every 15 seconds for 16 minutes (64 samples, 20:30 to 20:46 on
2026-12-30), with the normal PiAware load and no fan:

| | Minimum | Average | Maximum |
|---|---|---|---|
| CPU temperature | 43.3 °C | 44.7 °C | 46.3 °C |
| Load average (1 min, 4 cores) | 0.40 | 0.71 | 1.03 |

The CPU frequency moved between 1.2 and 1.8 GHz. The room temperature was not
measured. With the script defaults (`MIN_TEMP` 40) the fan would run all the
time at this load; with the old unit's values too.

### Metrics

No node-exporter is installed or running, nothing listens on port 9100, and
neither `/var/lib/node_exporter` nor `/var/lib/node-exporter` exists.

## 3. Hypotheses

### H14. lgpio on Python 3.15 — confirmed, with a way out

- PyPI: the latest release is 0.2.2.0 (2024-03-29). Wheels exist for CPython
  3.9 to 3.12 on aarch64, x86_64 and armv7l; none for 3.13 or later.
  Source: `https://pypi.org/pypi/lgpio/json`.
- Fedora 45 has no lgpio package: `dnf repoquery` finds nothing for `lgpio*`,
  `python3-lgpio*` or `python3dist(lgpio)`. It does have `libgpiod` 2.3.2 and
  its Python binding, which have no PWM.
- The source distribution of 0.2.2.0 does **not** compile on Fedora 45 with
  Python 3.15: `lgpio_wrap.c` uses `PyInt_Check`, `PyInt_AsLong`,
  `PyInt_FromLong` and `PyString_FromString`, which are Python 2 names.
  Tried in a `fedora:45` aarch64 container.
- Upstream `joan2937/lg` is still alive: the last commit on `master` is
  `bcccd78` (2026-02-24), 13 commits after tag `v0.2.2`. Its `lgpio.i` still
  contains the same Python 2 names.
- Building that commit on Fedora 45 **works** when the four names are mapped
  with compiler defines (`-DPyInt_Check=PyLong_Check` and so on) and the
  module is linked statically (`PYPI=1`). Result:
  `lgpio-0.2.2.0-cp315-cp315-linux_aarch64.whl`; `import lgpio` succeeds on
  Python 3.15.3 and `tx_pwm` is present.
- The 3.12 wheel installs and imports in `python:3.12-slim` on aarch64.

### H15. GPIO character device ABI — confirmed compatible on paper

- lg uses only the v2 ABI: `lgGpio.c` calls `GPIO_V2_GET_LINE_IOCTL` and the
  `GPIO_V2_LINE_FLAG_*` flags, and no v1 handle requests.
- The kernel of the Pi has `CONFIG_GPIO_CDEV=y` and also
  `CONFIG_GPIO_CDEV_V1=y`. A v2 line-info ioctl on `/dev/gpiochip0` succeeded
  (that is how line 18 was read).
- Not yet shown: that `tx_pwm` actually toggles the line on this kernel. That
  is the first test of phase 1.

### H16. Software-timed PWM under load — undecided

`tx_pwm` is documented as software timed, 0.1 to 10000 Hz. The Pi runs two
SDR decoders with a load average around 0.8 on four cores. The CPU cost and
the stability of the signal are measured in phase 1.

### H17. Fan behaviour with a released line — undecided

No official statement was found. A reader comment on CNX Software says the
fan "just runs at max speed" when no driver controls it, which suggests that
a floating control wire means "on". To be measured in phase 1 before the
fail-safe design is fixed (decision D7).

## 4. Base image comparison

Both variants were built for `linux/arm64` on the workstation.

| | A: `python:3.12-slim` | B: `fedora:45` → `fedora-minimal:45` |
|---|---|---|
| Base size | 149 MB | 152 MB (`fedora-minimal`), 208 MB (`fedora`) |
| Result with Python and lgpio | **159 MB** | **220 MB** |
| Python | 3.12.16 | 3.15.3 |
| lgpio | wheel from PyPI, no compiler | built from git with gcc and swig in a build stage |
| Patch | none | four `-D` defines |

The current image is 926 MB according to the README. The recommendation is
in decision D4.

## 5. The fan and the wiring

The official Raspberry Pi 4 Case Fan has three leads. The product page says
to connect them as shown in its diagram and that the default fan GPIO is 14;
the reseller pages give the table red → pin 4 (5 V), black → pin 6 (GND),
blue → pin 8 (GPIO 14). Raspberry Pi describes the blue lead as the control
input and drives it with the `gpio-fan` overlay, that is: on or off.

Proposed wiring for this project, the same except for the control lead:

| Lead | Function | Physical pin | Note |
|---|---|---|---|
| Red | 5 V | 4 | |
| Black | GND | 6 | |
| Blue | Control | **12** (GPIO 18) | not pin 8: GPIO 14 is the UART |

```
        3V3  (1) (2)  5V
      GPIO2  (3) (4)  5V      <- red
      GPIO3  (5) (6)  GND     <- black
      GPIO4  (7) (8)  GPIO14     (UART TXD, leave free)
        GND  (9) (10) GPIO15     (UART RXD, leave free)
     GPIO17 (11) (12) GPIO18  <- blue
```

To check by the owner before connecting: that the three leads have separate
connectors, so the blue one can reach pin 12, and that nothing 5 V touches
pin 12. The colour-to-pin table comes from reseller pages; the diagram on the
official page could not be read as text.

## 6. Sources

- PyPI lgpio: <https://pypi.org/pypi/lgpio/json>
- lg source: <https://github.com/joan2937/lg> (`lgGpio.c`, `PY_LGPIO/lgpio.i`,
  `PY_LGPIO/setup.py`)
- lgpio documentation: <http://abyz.me.uk/lg/py_lgpio.html#tx_pwm>
- Case Fan product page: <https://www.raspberrypi.com/products/raspberry-pi-4-case-fan/>
- Case Fan announcement: <https://www.raspberrypi.com/news/new-raspberry-pi-4-case-fan/>
- Case Fan pin table: <https://shop.pimoroni.com/products/raspberry-pi-4-case-fan>,
  <https://thepihut.com/products/raspberry-pi-4-case-fan>
- Reader comment on an uncontrolled fan:
  <https://www.cnx-software.com/2020/11/30/official-raspberry-pi-4-case-fan-adds-cooling-to-raspberry-pi-4-case/>
- Pi configuration: `raspberry-fedora-piaware` (`CLAUDE.md`,
  `docs/STATUS.md`, `ansible/host.yml`, `components/healthcheck`)
