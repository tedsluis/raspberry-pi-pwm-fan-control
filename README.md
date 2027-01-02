# Raspberry Pi PWM fan control

Controls a fan on a Raspberry Pi from the CPU temperature: off when the Pi is
cool, faster as it gets hotter. A small Python script,
[fan.py](fan.py), drives the fan's control lead with software PWM through the
GPIO character device (`/dev/gpiochipN`), using the
[lgpio](https://github.com/joan2937/lg) module. It runs in a container as a
systemd service.

Highlights:

* No device-tree overlay and no legacy `/sys/class/gpio`: it works on a
  standard Fedora installation.
* Fails safe as far as software can: when the script stops, crashes, is
  killed or cannot read the temperature, it leaves the control line high,
  which makes the official fan run. See [Failing safe](#failing-safe) for
  what that does not cover.
* A container image of about 150 MB for aarch64 (64-bit only) on
  `ghcr.io/tedsluis/raspberry-pi-pwm-fan-control`.
* Optional metrics for the Prometheus node-exporter.

The script was originally based on
<https://github.com/DriftKingTW/Raspberry-Pi-PWM-Fan-Control>; it now uses
lgpio so that it works with the character device interface of current
kernels.

## Supported platform

Tested on a **Raspberry Pi 4B with Fedora 45 (aarch64)**, Podman 6 and the
official Raspberry Pi 4 Case Fan. Nothing else is tested with version 2.
Version 1 was tested on the Pi 2B, 3B+ and 4B.

The published image is for 64-bit ARM (aarch64) only. There is no image for a
32-bit system (a Pi Zero or Pi 1, or a 32-bit Raspberry Pi OS on a newer
model): run the script [without a container](#without-a-container) there.

### Other models: expected, not tested

| Model | Published image | GPIO chip found by label | Expected |
|---|---|---|---|
| 3B+ | yes, on a 64-bit system | yes, `pinctrl-bcm2835` | works as on the 4B |
| 2B rev. 1.2 and 1.3 | yes, on a 64-bit system | yes, `pinctrl-bcm2835` | as the 3B+, but slower |
| 2B rev. 1.1 | no: 32-bit | yes, `pinctrl-bcm2835` | only without a container |
| 5 | yes | no, `pinctrl-rp1` | only with `--gpio-chip`; use its fan connector instead |

* **3B+ and 2B.** The header and GPIO 18 are the same as on the 4B. The 2B
  rev. 1.1 has a 32-bit processor (BCM2836, ARMv7); the later revisions have
  the 64-bit processor of the Pi 3
  ([processors](https://www.raspberrypi.com/documentation/computers/processors.html)).
  Fedora has no 32-bit ARM release since Fedora 37 and does not support the
  2B ([Fedora on Raspberry Pi](https://docs.fedoraproject.org/en-US/quick-docs/raspberry-pi/)),
  so a 2B needs another distribution. That the chip on these models has the
  label `pinctrl-bcm2835` follows from the kernel driver; it was not checked
  on a board.
* **Raspberry Pi 5.** It has its own four-pin fan connector with a
  tachometer lead, controlled by the firmware and the kernel
  ([documentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html)).
  Use that; this project is not meant for it. The header pins are on
  another chip there, labelled `pinctrl-rp1`, which is `gpiochip4` on older
  kernels and `gpiochip0` on newer ones
  ([GPIO whitepaper](https://pip-assets.raspberrypi.com/categories/685-app-notes-guides-whitepapers/documents/RP-006553-WP-2-A%20history%20of%20GPIO%20usage%20on%20Raspberry%20Pi%20devices,%20and%20current%20best%20practices.pdf)).
  The script does not know that label and stops, unless the chip is named
  with `--gpio-chip`. Whether lgpio's software PWM then drives a fan on the
  header was not tried and not found documented.
* **Failing safe on another model.** That the fan runs when the control
  line is released was measured on the 4B only (see
  [Failing safe](#failing-safe)). The 2B and 3B+ set the pull-up through
  other registers than the 4B
  ([kernel patch](https://patchwork.kernel.org/patch/11051681/)); the
  BCM2835 datasheet is quoted as saying
  that pull-ups stay even when the core is off, which suggests the same
  behaviour, but nobody measured it here. For the Pi 5 nothing is known.
  Do not rely on it without a test.

Other distributions with Podman or Docker are expected to work on these
models and are not tested either.

## The fan and the wiring

A fan that can be controlled has a third lead next to 5 V and ground. The
[official Raspberry Pi 4 Case Fan](https://www.raspberrypi.com/products/raspberry-pi-4-case-fan/)
has three leads:

| Lead | Function | Physical pin |
|---|---|---|
| Red | 5 V | 4 |
| Black | Ground | 6 |
| Blue | Control | 12 (GPIO 18) |

```
        3V3  (1) (2)  5V
      GPIO2  (3) (4)  5V      <- red
      GPIO3  (5) (6)  GND     <- black
      GPIO4  (7) (8)  GPIO14     (serial console, leave free)
        GND  (9) (10) GPIO15     (serial console, leave free)
     GPIO17 (11) (12) GPIO18  <- blue
```

Raspberry Pi OS uses GPIO 14 (pin 8) for this fan. That pin is the serial
console on Fedora, so this project uses GPIO 18. Any GPIO of the header that
no overlay or other program uses works, because the PWM signal is made in
software; set it with `--pwm-gpio`.

> **Warning.** The GPIO pins work at 3.3 V and are not 5 V tolerant. Never
> connect the 5 V lead, or a tachometer lead that is pulled up to 5 V, to a
> GPIO pin: it can destroy the Pi. Connect the fan with the Pi switched off
> and check the pins twice.

The official fan (ADDA AD0205DX-K59, 30 mm) in a 3D-printed holder, so that
it fits like a 40 mm fan:

[![fan in holder raspberry](images/fan-in-holder.png)](images/fan-in-holder.png)
[![fan and holder raspberry](images/fan-and-holder.png)](images/fan-and-holder.png)

### How the control works

PWM ([pulse-width modulation](https://en.wikipedia.org/wiki/Pulse-width_modulation))
switches the control lead on and off quickly. The share of the time it is on
is the duty cycle:

```
                  ----------        ----------
                  |        |        |        |
         ----------        ----------        ----------

                  <--------><------->
                     T on     T off              duty cycle = T on / T x 100 %
                  <----------------->
                          T
```

For the official Case Fan a high level means on and a low level means off.
Measured on a Pi 4B (see [docs/measurements.md](docs/measurements.md)):

| Frequency | CPU use of the script | Remark |
|---|---|---|
| 10000 Hz | 27 % of one core | does not cool below about 40 % duty |
| 1000 Hz | 4.7 % | |
| 100 Hz | 0.8 % | cooling follows the duty; **recommended** |
| 25 Hz | 0.4 % | |

The default of `--pwm-freq` is still 10000, as in version 1. For the official
Case Fan use `--pwm-freq=100` and `--fan-low=40`: it was seen to start from
standstill at 40 %. Below 40 % that was not measured; add `--kick-time=2`
for a lower `--fan-low`.

> **Four-wire PC fans (Noctua and others)** are not tested with this project
> and do not fit it well. Their PWM input is specified for 25 kHz (21 to
> 28 kHz), above the 10 kHz that lgpio can make, and the fan itself pulls
> that input up, on some models to 5 V. Measure the open voltage of the PWM
> lead first and never connect a lead that carries more than 3.3 V to a GPIO
> pin.

## Installation

All commands run as root.

### As a systemd service (Quadlet)

On a host with SELinux in enforcing mode (the default on Fedora), containers
first need permission to use host devices:

```
setsebool -P container_use_devices on
```

Then install the unit and start the service:

```
curl -fLo /etc/containers/systemd/raspberryfan.container \
    https://raw.githubusercontent.com/tedsluis/raspberry-pi-pwm-fan-control/v2.1.1/raspberryfan.container
podman pull ghcr.io/tedsluis/raspberry-pi-pwm-fan-control:2.1.1
systemctl daemon-reload
systemctl start raspberryfan.service
systemctl status raspberryfan.service
journalctl -u raspberryfan.service
```

The file is called `raspberryfan.container` and the service
`raspberryfan.service`: at `systemctl daemon-reload` and at boot, Podman's
Quadlet generator makes the service from the `.container` file. There is no
`raspberryfan.service` file to install, and `systemctl enable` does not work
on a generated unit; the `[Install]` section of the `.container` file makes
the service start at boot.

[raspberryfan.container](raspberryfan.container) contains the settings for
the official Case Fan on GPIO 18; edit the options under `Exec=` for another
fan or other temperatures, and run `systemctl daemon-reload` and
`systemctl restart raspberryfan.service` afterwards. Take the unit from the
same version tag as the image, as above. The service does not wait for the
network and is restarted by systemd whenever it ends. Stop it with
`systemctl stop raspberryfan.service`; after `podman stop` systemd starts it
again. The container has a read-only file system, no capabilities, no
network, and only the one GPIO device.

### Try it by hand

```
podman run -it --rm --device=/dev/gpiochip0 \
    ghcr.io/tedsluis/raspberry-pi-pwm-fan-control:2.1.1 \
    /usr/bin/python3 /src/fan.py --pwm-freq=100 --fan-low=40 --verbose

INFO fan.py 2.1.1: min-temp=40 max-temp=60 fan-low=40 fan-high=100 wait-time=1 pwm-gpio=18 pwm-freq=100 hysteresis=2 kick-time=0 status-time=3600 pull-up=on node-exporter=off
INFO using GPIO chip 0 (pinctrl-bcm2711)
INFO first reading 40.4 degrees: fan at 40 %
DEBUG fan speed: 40  temp: 40.407
DEBUG fan speed: 43  temp: 40.894
```

Stop with Ctrl-C; the fan then runs at full speed.

Podman and Docker are interchangeable here: replace `podman` by `docker`.
The options that the Quadlet adds are `--network=none --read-only
--cap-drop=all --security-opt=no-new-privileges`.

### Build the image yourself

```
git clone https://github.com/tedsluis/raspberry-pi-pwm-fan-control.git
cd raspberry-pi-pwm-fan-control
podman build --tag raspberry-pi-pwm-fan-control .
```

On another architecture add `--platform linux/arm64` (needs
`qemu-user-static`). Then use `localhost/raspberry-pi-pwm-fan-control` as the
image.

### Without a container

`fan.py` is a single file. It needs Python 3.10 to 3.12 and lgpio; there is
no lgpio wheel for newer Python versions. `requirements.txt` holds the hashes
of the wheels for CPython 3.12 on aarch64 and x86_64 only, so the commands
below work with Python 3.12 on a 64-bit system. With another Python version
or on a 32-bit system, install `lgpio==0.2.2.0` without `--require-hashes`;
that is not tested. PyPI has 32-bit wheels for ARMv7 only: a Pi Zero or Pi 1
(ARMv6) needs a wheel from elsewhere or a build from source.

Run these in a clone of this repository, as root or as a user that may open
`/dev/gpiochip0`:

```
python3.12 -m venv /opt/fan
/opt/fan/bin/pip install --require-hashes -r requirements.txt
/opt/fan/bin/python fan.py --pwm-freq=100 --fan-low=40 --verbose
```

## Options

```
fan.py [--min-temp C] [--max-temp C] [--fan-low PCT] [--fan-high PCT]
       [--wait-time SEC] [--pwm-gpio N] [--pwm-freq HZ] [--node-exporter]
       [-v|--verbose] [--hysteresis C] [--kick-time SEC] [--status-time SEC]
       [--gpio-chip N] [--no-pull-up] [--temp-file PATH]
       [--metrics-file PATH] [--version] [-h|--help]
```

| Option | Default | Meaning |
|---|---|---|
| `--min-temp` | 40 | Temperature (°C) at which the fan starts, at `--fan-low`. |
| `--max-temp` | 60 | Temperature at which the fan reaches `--fan-high`. Above it the fan runs at 100 %. |
| `--fan-low` | 20 | Duty cycle (%) at `--min-temp`. |
| `--fan-high` | 100 | Duty cycle (%) at `--max-temp`. |
| `--wait-time` | 1 | Seconds between two readings. |
| `--pwm-gpio` | 18 | GPIO (BCM number) of the control lead. |
| `--pwm-freq` | 10000 | PWM frequency in Hz, 0.1 to 10000. |
| `--node-exporter` | off | Write metrics for the node-exporter textfile collector. |
| `-v`, `--verbose` | off | Log every reading. |
| `--hysteresis` | 2 | A running fan stops only below `--min-temp` minus this value. 0 gives the behaviour of version 1. |
| `--kick-time` | 0 | Seconds at 100 % when the fan starts from standstill and at the first reading after the start, for fans that do not start at a low duty. 0 disables it. |
| `--status-time` | 3600 | Log the temperature and the fan speed once in this many seconds, as a sign of life. 0 disables it. |
| `--gpio-chip` | by label | Number of the GPIO chip. By default the chip labelled `pinctrl-bcm2711` or `pinctrl-bcm2835` is used; without such a chip the script stops. With this option any chip is accepted. |
| `--no-pull-up` | | Do not enable the internal pull-up on the control line. |
| `--temp-file` | `/sys/class/thermal/thermal_zone0/temp` | File with the temperature in millidegrees. |
| `--metrics-file` | `/var/lib/node_exporter/fan-metrics.prom` | Metrics file for `--node-exporter`. |

Between `--min-temp` and `--max-temp` the duty rises in steps of one degree
from `--fan-low` to `--fan-high`. The fan is set again only when the duty
changes.

The options and defaults of version 1 are unchanged, so an existing command
line keeps working. The differences are listed in
[CHANGELOG.md](CHANGELOG.md).

## Failing safe

The script does what software can do to keep the fan running when it does
not control it. This is best effort, not a guarantee:

* **Stop** (`systemctl stop`, `podman stop`, Ctrl-C): the script asks lgpio
  for 100 % and exits with status 0. If lgpio refuses, it says so and exits
  with status 1. With the Quadlet, systemd starts it again unless the stop
  came from `systemctl stop`.
* **Error** in the script or in lgpio: the same request for 100 %, exit
  status 1, and systemd starts it again.
* **Unreadable temperature**: 100 % for as long as it lasts.
* **Killed** (SIGKILL, out of memory, a crash of the container): the control
  line is released. The script enables the Pi's internal pull-up on the line
  when it starts. On the Pi 4B that setting was seen to stay after the
  release, so the line is high and the official fan runs.

What it does not cover:

* **Before the script has the line**: between power-on or a reboot and the
  start of the service (about 20 seconds on the Pi 4B), and for as long as
  the line cannot be claimed, the pin has its default pull-down. The
  official fan was seen to run in that state when it had just been powered,
  but nothing guarantees it.
* **The fan itself.** The script sets a level on a wire and cannot see
  whether the rotor turns: the official fan has no tachometer lead. A
  blocked or broken fan, a loose lead or a missing 5 V goes unnoticed.
* **A script that hangs** keeps the last duty; systemd restarts it only
  when it exits. The line `status: 38.2 degrees, fan at 48.7 %` that the
  script logs every hour (`--status-time`) shows that it still runs.
* **Another fan or another Pi.** The behaviour of a released line was
  measured with the official Case Fan on a Pi 4B only.

So keep an alarm on the CPU temperature next to it if the Pi matters.

Without the pull-up the official Case Fan keeps its last state when the line
is released, which can be "off". Use `--no-pull-up` only for a fan with a
different input.

## Metrics

With `--node-exporter` the script writes these metrics after every reading
to `/var/lib/node_exporter/fan-metrics.prom`, for the
[textfile collector](https://github.com/prometheus/node_exporter#textfile-collector)
of node-exporter:

```
# HELP raspberry_fan_speed Fan duty cycle in percent.
# TYPE raspberry_fan_speed gauge
raspberry_fan_speed 76
# HELP raspberry_fan_temp CPU temperature in degrees Celsius.
# TYPE raspberry_fan_temp gauge
raspberry_fan_temp 52.095
raspberry_fan_min_temp 40
raspberry_fan_max_temp 60
raspberry_fan_fan_low 40
raspberry_fan_fan_high 100
raspberry_fan_wait_time 1
raspberry_fan_pwm_gpio 18
raspberry_fan_freq 100
```

(The `# HELP` and `# TYPE` lines of the other metrics are left out here; the
values are those of the command below.)
The file is replaced atomically, so the collector never reads half a file.
When the temperature cannot be read, `raspberry_fan_temp` is `NaN`.
`raspberry_fan_speed` is the duty that the script asked for, not a measured
speed. The file stays when the script stops, so alert on its age
(`node_textfile_mtime_seconds`) and not only on its values.

Create the directory on the host, mount it in the container and point
node-exporter to it:

```
mkdir /var/lib/node_exporter
podman run -d --rm --name raspberryfan \
    -v /var/lib/node_exporter:/var/lib/node_exporter:Z \
    --device=/dev/gpiochip0 \
    ghcr.io/tedsluis/raspberry-pi-pwm-fan-control:2.1.1 \
    /usr/bin/python3 /src/fan.py --node-exporter --pwm-freq=100 --fan-low=40

node_exporter --collector.textfile.directory=/var/lib/node_exporter
```

Only root should be able to write in that directory. With SELinux, `:Z`
gives it a label that is private to this container; a node-exporter that
runs in a container of its own cannot read it then. Use `:z` on both mounts
in that case.

In the Quadlet, enable the `Volume=` line and add `--node-exporter` to
`Exec=`. A graph made with Prometheus and Grafana, with version 1:

[![fan speed graph raspberry](images/fan-speed-temp.png)](images/fan-speed-temp.png)

The fan speed follows the CPU temperature. In this graph the fan keeps the
CPU below 65 °C under full load.

## Troubleshooting

**The fan does not run, or always runs at full speed.**
Check the wiring first. Run the script with `--verbose` and look at the duty
it sets. If the duty changes but the fan does not, lower the frequency
(`--pwm-freq=100`) and raise `--fan-low`; many fans do not start below a
certain duty, and `--kick-time=2` helps those. The official Case Fan does not
cool at 10 kHz below about 40 %. A fan with only two leads cannot be
controlled this way.

**`cannot control the fan: no GPIO device (/dev/gpiochip*) found`.**
The container has no GPIO device. Pass it with `--device=/dev/gpiochip0`
(`AddDevice=` in the Quadlet).

**`cannot control the fan: cannot open /dev/gpiochip0 (...)`.**
The device is there but cannot be opened. As root in a container with
SELinux enforcing, see the item about SELinux below; as another user, the
permissions on the device.

**`cannot control the fan: no GPIO chip with a known label (...) found: chip 0 is '...'`.**
The device is another chip than the one with the header pins; the message
gives its label. The chip numbers are not guaranteed. List the chips on the
host with `gpiodetect` (package `libgpiod-utils`); the header pins are on
the chip labelled `pinctrl-bcm2711` (Pi 4) or `pinctrl-bcm2835`. Pass that
device to the container. If the chip with the header pins has another label
on your board (`pinctrl-rp1` on a Raspberry Pi 5), name it with
`--gpio-chip`; version 2.0 tried chip 0 by itself. See
[Other models](#other-models-expected-not-tested).

**`cannot control the fan: 'can not open gpiochip'`.**
With `--gpio-chip=N` the script opens `/dev/gpiochipN` whatever its label;
this is what it says when that device is not in the container or cannot be
opened.

**`'GPIO busy'`.**
Another program or a device-tree overlay uses the line. `gpioinfo` shows the
consumer. Choose another line with `--pwm-gpio`, or remove the overlay.

**The device is in the container but cannot be opened, with SELinux enforcing.**
Look for the denial with `ausearch -m avc -ts recent`. Allow containers to
use devices with `setsebool -P container_use_devices on`. Do not switch
SELinux off. The container runs as root (rootful Podman), because the device
is `root:root` with mode 0600 on Fedora. Running as another user needs a rule
on the host that gives a group access to the device, a udev rule for example;
that is not tested.

**The script uses a lot of CPU.**
Software PWM costs CPU time in proportion to the frequency: 27 % of one core
at 10 kHz on a Pi 4B, under 1 % at 100 Hz. Lower `--pwm-freq`.

**The fan switches on and off all the time.**
The idle temperature is close to `--min-temp`. Raise `--hysteresis`, or
choose a `--min-temp` further from the idle temperature.

## Development

```
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff format --check . && .venv/bin/ruff check .
.venv/bin/python -m pytest
```

The tests use a fake lgpio module and a fake temperature file; no hardware is
needed. [tools/pwm_probe.py](tools/pwm_probe.py) is the script that was used
for the measurements on a real Pi. Design decisions and their reasons are in
[docs/decisions.md](docs/decisions.md).

A version tag (`v2.1.1`) makes the CI workflow publish the image to GHCR,
after lint, tests and a smoke test on an arm64 runner. It then creates the
[GitHub release](https://github.com/tedsluis/raspberry-pi-pwm-fan-control/releases)
from the section of [CHANGELOG.md](CHANGELOG.md) for that version, with the
reference of the image and its digest.

## Links

* lgpio: <https://github.com/joan2937/lg>, documentation of
  [`tx_pwm`](http://abyz.me.uk/lg/py_lgpio.html#tx_pwm)
* libgpiod, the tools `gpiodetect` and `gpioinfo`:
  <https://git.kernel.org/pub/scm/libs/libgpiod/libgpiod.git/about/>
* The original script: <https://github.com/DriftKingTW/Raspberry-Pi-PWM-Fan-Control>

## License

GPL-3.0, see [LICENSE](LICENSE). From version 2.1.0 the published image
contains the licence text in
`/usr/share/licenses/raspberry-pi-pwm-fan-control/`, and its labels
`org.opencontainers.image.version` and `org.opencontainers.image.revision`
name the version and the commit it was built from.

The first version of this script was derived from the script of DriftKingTW,
which is MIT licensed. None of that code is left in the current `fan.py`,
but the earlier versions in the git history contain it. Its copyright and
permission notice is in
[LICENSES/MIT-DriftKingTW.txt](LICENSES/MIT-DriftKingTW.txt).
